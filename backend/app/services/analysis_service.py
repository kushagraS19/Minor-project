from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import re
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.evidence import Evidence
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.schemas.analysis import (
    AnalysisResultResponse,
    ProgressAggregationDiagnosticsResponse,
    VisionResultDataResponse,
)
from app.schemas.vision import VisionObservationPayload, VisionProviderResponse
from app.services import ai_factory
from app.services.evidence_service import EvidenceNotFoundError
from app.services.media_preprocessing_service import MediaPreprocessingError
from app.services.project_service import ProjectPermissionError
from app.services.rag_indexing_service import sync_project_rag_safely
from app.services.schedule_service import (
    ActivityNotFoundError,
    _get_project_or_404,
    _verify_project_owner,
)
from app.services.vision_providers import (
    BaseVisionProvider,
    DisabledVisionProvider,
    preprocess_evidence_for_vision,
)

if TYPE_CHECKING:
    from app.services.progress_aggregation_service import ActivityProgressAggregation

VISION_ANALYSIS_TYPE = "vision_evidence_observation"
logger = logging.getLogger(__name__)
_SENSITIVE_FAILURE_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z\-_]{10,}|https?://\S+|x-goog-api-key|[A-Za-z]:\\|/\w+/uploads)",
    re.IGNORECASE,
)


class AnalysisJobNotFoundError(Exception):
    """Raised when an analysis job cannot be found in the project."""


class AnalysisResultNotFoundError(Exception):
    """Raised when an analysis result cannot be found in the project."""


class ProgressAggregationDiagnosticsNotFoundError(Exception):
    """Raised when an analysis result has no persisted aggregation diagnostics."""


class MalformedAnalysisResultError(Exception):
    """Raised when stored AnalysisResult JSON fails schema validation."""


class ActiveAnalysisJobExistsError(Exception):
    """Raised when an active (pending/processing) job already exists for an evidence item."""


class InvalidAnalysisJobStateError(Exception):
    """Raised when an analysis job is not in an eligible state for execution."""


@dataclass
class AnalysisProviderOutcome:
    """Structured outcome returned by an evidence analysis provider."""

    succeeded: bool
    provider_name: str
    message: str
    result_data: dict[str, Any] | None = None


@dataclass
class VisionPipelineExecutionResult:
    """Structured outcome of vision analysis and automatic deterministic progress aggregation."""

    job: AnalysisJob
    analysis_result: AnalysisResult | None
    aggregation: "ActivityProgressAggregation | None" = None
    progress_record: ProgressRecord | None = None
    created_progress_record: bool = False
    aggregation_error: str | None = None


def _serialize_aggregation_breakdown(
    aggregation: "ActivityProgressAggregation",
    *,
    progress_record_id: int | None,
) -> dict[str, Any]:
    """Serialize deterministic component estimates and coverage metrics for JSON persistence."""
    return {
        "status": aggregation.status.value,
        "observed_stage": aggregation.observed_stage.value,
        "estimated_progress": aggregation.estimated_progress,
        "model_confidence": aggregation.model_confidence,
        "observed_weight_ratio": aggregation.observed_weight_ratio,
        "effective_coverage_ratio": aggregation.effective_coverage_ratio,
        "missing_or_unassessable_weight_ratio": (
            aggregation.missing_or_unassessable_weight_ratio
        ),
        "assessable_component_count": aggregation.assessable_component_count,
        "remaining_work_estimate": aggregation.remaining_work_estimate,
        "uncertainty_notes": list(aggregation.uncertainty_notes),
        "insufficiency_reasons": list(aggregation.insufficiency_reasons),
        "calculation_summary": aggregation.calculation_summary,
        "progress_record_id": progress_record_id,
        "component_estimates": [
            {
                "component_type": item.component_type.value,
                "assessability_status": item.assessability_status.value,
                "estimated_progress": item.estimated_progress,
                "weight": item.weight,
                "effective_weight": item.effective_weight,
                "model_confidence": item.model_confidence,
                "matched_rule": item.matched_rule,
                "evidence_refs": list(item.evidence_refs),
                "visibility_limitations": list(item.visibility_limitations),
            }
            for item in aggregation.component_estimates
        ],
    }


class BaseAnalysisProvider(ABC):
    """Interface for future AI construction evidence analysis providers."""

    name: str = "base"

    @abstractmethod
    async def analyze_evidence(self, evidence: Evidence) -> AnalysisProviderOutcome:
        """Analyze the given evidence and return a structured outcome."""


class PlaceholderAnalysisProvider(BaseAnalysisProvider):
    """Placeholder provider used until an actual AI model is integrated."""

    name: str = "placeholder"

    async def analyze_evidence(self, evidence: Evidence) -> AnalysisProviderOutcome:
        return AnalysisProviderOutcome(
            succeeded=False,
            provider_name=self.name,
            message="AI analysis not configured",
            result_data=None,
        )


def _sanitize_failure_reason(message: str | None, fallback: str = "Vision analysis failed safely.") -> str:
    """Strip secrets, URLs, and filesystem paths from stored job failure messages."""
    if not message:
        return fallback
    cleaned = " ".join(message.replace("\x00", "").split())
    if not cleaned or _SENSITIVE_FAILURE_PATTERN.search(cleaned):
        return fallback
    return cleaned[:400]


def _build_analysis_result_payload(
    job: AnalysisJob,
    evidence: Evidence,
    vision_response: VisionProviderResponse,
    observation: VisionObservationPayload,
) -> dict[str, Any]:
    """Build sanitized JSON payload for AnalysisResult without raw media or progress percentages."""
    return {
        "analysis_job_id": job.id,
        "evidence_id": evidence.id,
        "provider_name": vision_response.provider_name,
        "model_name": vision_response.model_name,
        "media_type": evidence.media_type,
        "scene_description": observation.scene_description,
        "observed_stage": observation.observed_stage.value,
        "components": [comp.model_dump(mode="json") for comp in observation.components],
        "visibility_limitations": list(observation.visibility_limitations),
        "missing_visual_evidence": list(observation.missing_visual_evidence),
        "overall_confidence": observation.overall_confidence,
        "cannot_assess_reason": observation.cannot_assess_reason,
        "evidence_refs": list(vision_response.evidence_refs),
        "frame_timestamps_seconds": list(vision_response.frame_timestamps_seconds),
    }


async def _fail_analysis_job(
    db: AsyncSession,
    job_id: int,
    failure_reason: str,
    provider_name: str | None = None,
) -> AnalysisJob:
    """Mark an analysis job failed with a sanitized error message and completion timestamp."""
    await db.rollback()
    job = (
        await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
    ).scalar_one()
    now = datetime.now(timezone.utc)
    if job.started_at is None:
        job.started_at = now
    if provider_name is not None:
        job.provider_name = provider_name[:100]
    job.status = "failed"
    job.failure_reason = _sanitize_failure_reason(failure_reason)
    job.completed_at = now
    await db.commit()
    await db.refresh(job)
    await sync_project_rag_safely(job.project_id)
    return job


async def request_evidence_analysis(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
    sync_rag: bool = True,
) -> AnalysisJob:
    """Create a pending analysis job for an uploaded evidence record."""
    if user.role != UserRole.SITE_ENGINEER.value:
        raise ProjectPermissionError("Only assigned site engineers can request evidence analysis.")

    await _get_project_or_404(db, project_id)

    assignment_result = await db.execute(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.engineer_id == user.id,
        )
    )
    if assignment_result.scalar_one_or_none() is None:
        raise ProjectPermissionError("You are not assigned to this project.")

    evidence_result = await db.execute(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.project_id == project_id,
        )
    )
    evidence = evidence_result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Evidence record not found in this project.")
    if evidence.uploaded_by_id != user.id:
        raise ProjectPermissionError(
            "You can only request analysis for your own evidence submissions."
        )

    active_result = await db.execute(
        select(AnalysisJob).where(
            AnalysisJob.evidence_id == evidence.id,
            AnalysisJob.status.in_(("pending", "processing")),
        )
    )
    if active_result.scalar_one_or_none() is not None:
        raise ActiveAnalysisJobExistsError(
            "An active analysis job already exists for this evidence."
        )

    job = AnalysisJob(
        evidence_id=evidence.id,
        project_id=project_id,
        activity_id=evidence.activity_id,
        requested_by_id=user.id,
        status="pending",
        provider_name=PlaceholderAnalysisProvider.name,
    )
    db.add(job)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ActiveAnalysisJobExistsError(
            "An active analysis job already exists for this evidence."
        ) from exc

    await db.refresh(job)
    if sync_rag:
        await sync_project_rag_safely(project_id)
    return job


async def _execute_vision_analysis_stage(
    db: AsyncSession,
    job_id: int,
    vision_provider: BaseVisionProvider | None = None,
) -> tuple[AnalysisJob, AnalysisResult | None]:
    """Execute a pending AnalysisJob through preprocessing, vision analysis, and result persistence."""
    job = (
        await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
    ).scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")

    if job.status != "pending":
        raise InvalidAnalysisJobStateError(
            f"Only pending analysis jobs can be executed (current status: {job.status})."
        )

    # 1. Validate job, evidence, project, and activity relationships before processing
    evidence = (
        await db.execute(select(Evidence).where(Evidence.id == job.evidence_id))
    ).scalar_one_or_none()
    project = (
        await db.execute(select(Project).where(Project.id == job.project_id))
    ).scalar_one_or_none()
    activity = (
        await db.execute(select(Activity).where(Activity.id == job.activity_id))
    ).scalar_one_or_none()

    if (
        evidence is None
        or project is None
        or activity is None
        or evidence.project_id != job.project_id
        or evidence.activity_id != job.activity_id
        or activity.project_id != job.project_id
    ):
        failed = await _fail_analysis_job(
            db,
            job_id,
            "Inconsistent job, evidence, project, or activity relationships.",
        )
        return failed, None

    # 2. Select provider and mark job processing
    active_vision = vision_provider or ai_factory.get_vision_provider()
    job.status = "processing"
    job.provider_name = active_vision.name[:100]
    job.started_at = datetime.now(timezone.utc)
    job.failure_reason = None
    await db.commit()
    await db.refresh(job)

    if isinstance(active_vision, DisabledVisionProvider):
        failed = await _fail_analysis_job(
            db,
            job.id,
            active_vision.reason,
            provider_name=active_vision.name,
        )
        return failed, None

    # 3. Load submitted project schedule context and preprocess evidence via Phase 8.2
    from app.models.milestone import Milestone

    project_activities = list(
        (
            await db.execute(
                select(Activity)
                .where(Activity.project_id == job.project_id)
                .order_by(Activity.planned_start_date.asc(), Activity.id.asc())
                .limit(12)
            )
        )
        .scalars()
        .all()
    )
    project_milestones = list(
        (
            await db.execute(
                select(Milestone)
                .where(Milestone.project_id == job.project_id)
                .order_by(Milestone.planned_date.asc(), Milestone.id.asc())
                .limit(8)
            )
        )
        .scalars()
        .all()
    )
    target_duration = (activity.planned_end_date - activity.planned_start_date).days + 1
    schedule_parts = [
        f"Target Activity '{activity.name}' ({activity.planned_start_date.isoformat()} to "
        f"{activity.planned_end_date.isoformat()}, {target_duration}d, status={activity.status}"
        f"{', desc=' + activity.description[:120] if activity.description else ''})"
    ]
    if project_activities:
        act_list_str = "; ".join(
            f"#{a.id} {a.name} [{a.planned_start_date.isoformat()}..{a.planned_end_date.isoformat()}]"
            for a in project_activities
        )
        schedule_parts.append(f"Project Activities: {act_list_str}")
    if project_milestones:
        ms_list_str = "; ".join(
            f"{m.name} (target {m.planned_date.isoformat()}, {m.status})"
            for m in project_milestones
        )
        schedule_parts.append(f"Milestones: {ms_list_str}")
    schedule_context = " | ".join(schedule_parts)

    try:
        vision_request = await asyncio.to_thread(
            preprocess_evidence_for_vision,
            evidence,
            construction_type=project.name,
            activity_name=activity.name,
            schedule_context=schedule_context,
        )
    except EvidenceNotFoundError:
        failed = await _fail_analysis_job(
            db,
            job.id,
            "Associated evidence media file is missing from storage.",
            provider_name=active_vision.name,
        )
        return failed, None
    except MediaPreprocessingError as exc:
        failed = await _fail_analysis_job(
            db,
            job.id,
            str(exc),
            provider_name=active_vision.name,
        )
        return failed, None
    except Exception:
        failed = await _fail_analysis_job(
            db,
            job.id,
            "Media preprocessing failed safely.",
            provider_name=active_vision.name,
        )
        return failed, None

    # 4. Call vision provider and validate returned observations strictly
    try:
        vision_response = await active_vision.analyze_media(vision_request)
    except Exception:
        failed = await _fail_analysis_job(
            db,
            job.id,
            "Vision provider execution failed safely.",
            provider_name=active_vision.name,
        )
        return failed, None

    if (
        not vision_response.success
        or vision_response.provider_name == "disabled"
        or vision_response.observation is None
    ):
        failed = await _fail_analysis_job(
            db,
            job.id,
            vision_response.error_message or "Vision analysis did not return a valid result.",
            provider_name=vision_response.provider_name or active_vision.name,
        )
        return failed, None

    try:
        observation = VisionObservationPayload.model_validate(vision_response.observation)
    except ValidationError:
        failed = await _fail_analysis_job(
            db,
            job.id,
            "Vision provider returned invalid or incomplete structured observations.",
            provider_name=vision_response.provider_name,
        )
        return failed, None

    # 5. Persist AnalysisResult FIRST and mark job completed only after flush/commit succeeds
    result_payload = _build_analysis_result_payload(
        job=job,
        evidence=evidence,
        vision_response=vision_response,
        observation=observation,
    )
    analysis_result = AnalysisResult(
        project_id=job.project_id,
        activity_id=job.activity_id,
        analysis_type=VISION_ANALYSIS_TYPE,
        result=result_payload,
        confidence=observation.overall_confidence,
        model_version=f"{vision_response.provider_name}:{vision_response.model_name}"[:100],
    )

    try:
        db.add(analysis_result)
        await db.flush()

        job.status = "completed"
        job.provider_name = vision_response.provider_name[:100]
        job.failure_reason = None
        job.completed_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception:
        failed = await _fail_analysis_job(
            db,
            job.id,
            "Failed to persist vision analysis result safely.",
            provider_name=vision_response.provider_name,
        )
        return failed, None

    await db.refresh(analysis_result)
    await db.refresh(job)
    return job, analysis_result


async def execute_vision_analysis_pipeline(
    db: AsyncSession,
    job_id: int,
    vision_provider: BaseVisionProvider | None = None,
) -> VisionPipelineExecutionResult:
    """Execute vision analysis and automatically trigger deterministic progress aggregation.

    Transaction design (multiple sequential commits):
    1. Vision preprocessing/inference commits ``AnalysisResult`` and marks
       ``AnalysisJob`` ``"completed"`` before progress aggregation runs so that
       downstream aggregation failures never delete persisted observations or leave
       ``AnalysisJob`` stuck in ``"processing"``.
    2. Deterministic ``aggregate_and_persist_ai_progress()`` runs in a guarded
       step: ``ESTIMATED`` persists an ``ai_estimate`` ``ProgressRecord``,
       ``INSUFFICIENT_EVIDENCE`` persists no ``ProgressRecord`` while keeping
       component diagnostics, and unexpected aggregation errors roll back cleanly
       while recording a sanitized diagnostic without failing the vision job.
    3. RAG synchronization runs via isolated ``sync_project_rag_safely()``.
    """
    job, analysis_result = await _execute_vision_analysis_stage(
        db, job_id, vision_provider=vision_provider
    )
    if analysis_result is None:
        return VisionPipelineExecutionResult(job=job, analysis_result=None)

    analysis_result_id = analysis_result.id
    persisted_job_id = job.id
    project_id = job.project_id

    aggregation: "ActivityProgressAggregation | None" = None
    progress_record: ProgressRecord | None = None
    progress_record_id: int | None = None
    created_progress_record = False
    aggregation_error: str | None = None

    try:
        from app.services import progress_aggregation_service

        aggregation, progress_record, created_progress_record = (
            await progress_aggregation_service.aggregate_and_persist_ai_progress(
                db, analysis_result_id
            )
        )
        if progress_record is not None:
            progress_record_id = progress_record.id
    except Exception:
        await db.rollback()
        aggregation_error = "Deterministic progress aggregation failed safely."

    try:
        refreshed_result = (
            await db.execute(
                select(AnalysisResult)
                .where(AnalysisResult.id == analysis_result_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        base_payload = (
            dict(refreshed_result.result)
            if isinstance(refreshed_result.result, dict)
            else {}
        )
        if aggregation is not None:
            base_payload["progress_aggregation"] = _serialize_aggregation_breakdown(
                aggregation,
                progress_record_id=progress_record_id,
            )
        else:
            base_payload["progress_aggregation"] = {
                "status": "aggregation_failed",
                "error": aggregation_error
                or "Deterministic progress aggregation failed safely.",
            }
        refreshed_result.result = base_payload
        await db.commit()
        await db.refresh(refreshed_result)
        analysis_result = refreshed_result
    except Exception:
        await db.rollback()
        if aggregation_error is None:
            aggregation_error = "Failed to persist progress aggregation diagnostics safely."
        try:
            analysis_result = (
                await db.execute(
                    select(AnalysisResult)
                    .where(AnalysisResult.id == analysis_result_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
        except Exception:
            pass

    try:
        job = (
            await db.execute(
                select(AnalysisJob)
                .where(AnalysisJob.id == persisted_job_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        if progress_record_id is not None:
            progress_record = (
                await db.execute(
                    select(ProgressRecord)
                    .where(ProgressRecord.id == progress_record_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
    except Exception:
        pass

    # create_ai_progress_record() already runs sync_project_rag_safely() on creation.
    if not created_progress_record:
        await sync_project_rag_safely(project_id)

    return VisionPipelineExecutionResult(
        job=job,
        analysis_result=analysis_result,
        aggregation=aggregation,
        progress_record=progress_record,
        created_progress_record=created_progress_record,
        aggregation_error=aggregation_error,
    )


async def execute_vision_analysis_job(
    db: AsyncSession,
    job_id: int,
    vision_provider: BaseVisionProvider | None = None,
) -> tuple[AnalysisJob, AnalysisResult | None]:
    """Execute a pending AnalysisJob including deterministic progress aggregation."""
    pipeline_result = await execute_vision_analysis_pipeline(
        db, job_id, vision_provider=vision_provider
    )
    return pipeline_result.job, pipeline_result.analysis_result


async def process_analysis_job(
    db: AsyncSession,
    job_id: int,
    provider: BaseAnalysisProvider | None = None,
) -> AnalysisJob:
    """Execute an analysis job using the configured provider without leaking internal errors."""
    active_provider = provider or PlaceholderAnalysisProvider()

    job_result = await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
    job = job_result.scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")

    evidence_result = await db.execute(
        select(Evidence).where(Evidence.id == job.evidence_id)
    )
    evidence = evidence_result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Associated evidence record not found.")

    job.status = "processing"
    job.provider_name = active_provider.name
    job.started_at = datetime.now(timezone.utc)
    await db.commit()

    try:
        outcome = await active_provider.analyze_evidence(evidence)
    except Exception:
        await db.rollback()
        refreshed = (
            await db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id))
        ).scalar_one()
        refreshed.status = "failed"
        refreshed.failure_reason = "Analysis processing failed safely."
        refreshed.completed_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(refreshed)
        await sync_project_rag_safely(refreshed.project_id)
        return refreshed

    job.completed_at = datetime.now(timezone.utc)
    if outcome.succeeded:
        job.status = "completed"
        job.failure_reason = None
    else:
        job.status = "failed"
        job.failure_reason = outcome.message

    await db.commit()
    await db.refresh(job)
    await sync_project_rag_safely(job.project_id)
    return job


async def list_project_analysis_jobs(
    db: AsyncSession,
    project_id: int,
    user: User,
    evidence_id: int | None = None,
) -> list[AnalysisJob]:
    """List analysis jobs for a project owned by the authenticated manager."""
    await _verify_project_owner(db, project_id, user)

    query = select(AnalysisJob).where(AnalysisJob.project_id == project_id)
    if evidence_id is not None:
        query = query.where(AnalysisJob.evidence_id == evidence_id)
    query = query.order_by(AnalysisJob.id.asc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_analysis_job(
    db: AsyncSession,
    project_id: int,
    job_id: int,
    user: User,
) -> AnalysisJob:
    """Get a single analysis job for a project owned by the authenticated manager."""
    await _verify_project_owner(db, project_id, user)

    result = await db.execute(
        select(AnalysisJob).where(
            AnalysisJob.id == job_id,
            AnalysisJob.project_id == project_id,
        )
    )
    job = result.scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")
    return job


def _validate_and_serialize_analysis_result(
    row: AnalysisResult,
) -> AnalysisResultResponse:
    """Validate stored AnalysisResult JSON before returning API responses."""
    raw_payload = row.result
    if not isinstance(raw_payload, dict):
        logger.warning(
            "Stored AnalysisResult %s in project %s has non-object JSON payload.",
            row.id,
            row.project_id,
        )
        raise MalformedAnalysisResultError("Stored analysis result data is invalid.")

    try:
        validated_result = VisionResultDataResponse.model_validate(raw_payload)
        raw_agg = raw_payload.get("progress_aggregation")
        if raw_agg is None:
            validated_agg = None
            has_agg = False
        else:
            validated_agg = ProgressAggregationDiagnosticsResponse.model_validate(
                raw_agg
            )
            has_agg = True
    except ValidationError as exc:
        error_summary = [(err.get("loc"), err.get("type")) for err in exc.errors()]
        logger.warning(
            "Stored AnalysisResult %s in project %s failed response validation: %s",
            row.id,
            row.project_id,
            error_summary,
        )
        raise MalformedAnalysisResultError(
            "Stored analysis result data is invalid."
        ) from exc

    return AnalysisResultResponse(
        id=row.id,
        project_id=row.project_id,
        activity_id=row.activity_id,
        analysis_job_id=validated_result.analysis_job_id,
        evidence_id=validated_result.evidence_id,
        analysis_type=row.analysis_type,
        confidence=row.confidence,
        model_version=row.model_version,
        created_at=row.created_at,
        result=validated_result,
        progress_aggregation=validated_agg,
        has_aggregation_diagnostics=has_agg,
    )


async def list_project_analysis_results(
    db: AsyncSession,
    project_id: int,
    user: User,
    *,
    activity_id: int | None = None,
    evidence_id: int | None = None,
    analysis_job_id: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[AnalysisResultResponse]:
    """List persisted analysis results for a project owned by the authenticated manager."""
    await _verify_project_owner(db, project_id, user)

    if activity_id is not None:
        activity_exists = (
            await db.execute(
                select(Activity.id).where(
                    Activity.id == activity_id,
                    Activity.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if activity_exists is None:
            raise ActivityNotFoundError("Activity not found in this project.")

    if evidence_id is not None:
        evidence_exists = (
            await db.execute(
                select(Evidence.id).where(
                    Evidence.id == evidence_id,
                    Evidence.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if evidence_exists is None:
            raise EvidenceNotFoundError("Evidence record not found in this project.")

    if analysis_job_id is not None:
        job_exists = (
            await db.execute(
                select(AnalysisJob.id).where(
                    AnalysisJob.id == analysis_job_id,
                    AnalysisJob.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if job_exists is None:
            raise AnalysisJobNotFoundError("Analysis job not found in this project.")

    query = select(AnalysisResult).where(AnalysisResult.project_id == project_id)
    if activity_id is not None:
        query = query.where(AnalysisResult.activity_id == activity_id)
    query = query.order_by(AnalysisResult.id.asc())

    rows = list((await db.execute(query)).scalars().all())
    matched_rows: list[AnalysisResult] = []
    for row in rows:
        payload = row.result if isinstance(row.result, dict) else None
        if evidence_id is not None and (
            payload is None or payload.get("evidence_id") != evidence_id
        ):
            continue
        if analysis_job_id is not None and (
            payload is None or payload.get("analysis_job_id") != analysis_job_id
        ):
            continue
        matched_rows.append(row)

    paged_rows = (
        matched_rows[offset : offset + limit]
        if limit is not None
        else matched_rows[offset:]
    )
    return [_validate_and_serialize_analysis_result(row) for row in paged_rows]


async def get_analysis_result(
    db: AsyncSession,
    project_id: int,
    result_id: int,
    user: User,
) -> AnalysisResultResponse:
    """Retrieve and validate one persisted analysis result for an owned project."""
    await _verify_project_owner(db, project_id, user)

    row = (
        await db.execute(
            select(AnalysisResult).where(
                AnalysisResult.id == result_id,
                AnalysisResult.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise AnalysisResultNotFoundError("Analysis result not found.")

    return _validate_and_serialize_analysis_result(row)


async def get_analysis_result_progress_aggregation(
    db: AsyncSession,
    project_id: int,
    result_id: int,
    user: User,
) -> ProgressAggregationDiagnosticsResponse:
    """Retrieve persisted deterministic aggregation diagnostics for an analysis result."""
    analysis_result = await get_analysis_result(db, project_id, result_id, user)
    if analysis_result.progress_aggregation is None:
        raise ProgressAggregationDiagnosticsNotFoundError(
            "Progress aggregation diagnostics are not available for this analysis result."
        )
    return analysis_result.progress_aggregation
