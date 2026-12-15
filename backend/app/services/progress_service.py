import math

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.evidence import Evidence
from app.models.progress_record import ProgressRecord
from app.models.user import User
from app.schemas.progress import ManualProgressConfirmRequest, ProgressSource
from app.services.analysis_service import (
    AnalysisJobNotFoundError,
    PlaceholderAnalysisProvider,
)
from app.services.evidence_service import EvidenceNotFoundError
from app.services.rag_indexing_service import sync_project_rag_safely
from app.services.schedule_service import (
    ActivityNotFoundError,
    _verify_project_owner,
    _verify_project_read_access,
)


class ProgressRecordNotFoundError(Exception):
    """Raised when no progress record exists for the specified activity."""


class InvalidAnalysisProgressError(Exception):
    """Raised when attempting to record AI progress from invalid or placeholder jobs."""


def _is_duplicate_ai_job_error(exc: IntegrityError) -> bool:
    """Return True only when IntegrityError was raised by uq_progress_records_ai_estimate_job."""
    orig = exc.orig
    if orig is None:
        return False
    pgcode = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    cause = getattr(orig, "__cause__", None)
    constraint_name = getattr(orig, "constraint_name", None) or getattr(
        cause, "constraint_name", None
    )
    if constraint_name == "uq_progress_records_ai_estimate_job":
        return True
    return pgcode == "23505" and "uq_progress_records_ai_estimate_job" in str(orig)


async def _get_activity_in_project(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
) -> Activity:
    result = await db.execute(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.project_id == project_id,
        )
    )
    activity = result.scalar_one_or_none()
    if activity is None:
        raise ActivityNotFoundError("Activity not found in this project.")
    return activity


async def confirm_activity_progress(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
    confirm_data: ManualProgressConfirmRequest,
) -> ProgressRecord:
    """Record a manager-confirmed progress snapshot without overwriting history."""
    await _verify_project_owner(db, project_id, user)
    activity = await _get_activity_in_project(db, project_id, activity_id)

    if confirm_data.evidence_id is not None:
        ev_result = await db.execute(
            select(Evidence).where(
                Evidence.id == confirm_data.evidence_id,
                Evidence.project_id == project_id,
                Evidence.activity_id == activity_id,
            )
        )
        if ev_result.scalar_one_or_none() is None:
            raise EvidenceNotFoundError(
                "Evidence record not found for this project activity."
            )

    record = ProgressRecord(
        project_id=project_id,
        activity_id=activity_id,
        evidence_id=confirm_data.evidence_id,
        analysis_job_id=None,
        recorded_by_id=user.id,
        source=ProgressSource.MANUAL_CONFIRMATION.value,
        progress_percentage=confirm_data.progress_percentage,
        remaining_work_estimate=confirm_data.remaining_work_estimate,
        confidence_score=None,
        notes=confirm_data.notes,
    )
    db.add(record)
    activity.progress = confirm_data.progress_percentage

    await db.commit()
    await db.refresh(record)
    await sync_project_rag_safely(project_id)
    return record


async def create_ai_progress_record(
    db: AsyncSession,
    analysis_job_id: int,
    progress_percentage: float,
    remaining_work_estimate: str | None = None,
    confidence_score: float | None = None,
    notes: str | None = None,
) -> ProgressRecord:
    """Create an AI-estimated progress record only from a completed real AI job."""
    job_result = await db.execute(
        select(AnalysisJob).where(AnalysisJob.id == analysis_job_id)
    )
    job = job_result.scalar_one_or_none()
    if job is None:
        raise AnalysisJobNotFoundError("Analysis job not found.")

    if job.provider_name == PlaceholderAnalysisProvider.name:
        raise InvalidAnalysisProgressError(
            "Cannot create AI progress record from placeholder analysis provider."
        )
    if job.status != "completed":
        raise InvalidAnalysisProgressError(
            "AI progress record can only be created from a completed analysis job."
        )

    if not math.isfinite(progress_percentage) or not (0.0 <= progress_percentage <= 100.0):
        raise InvalidAnalysisProgressError("Progress percentage must be between 0 and 100.")
    if confidence_score is not None and (
        not math.isfinite(confidence_score) or not (0.0 <= confidence_score <= 1.0)
    ):
        raise InvalidAnalysisProgressError("Confidence score must be between 0 and 1.")

    project_id = job.project_id
    activity_id = job.activity_id
    evidence_id = job.evidence_id
    job_id = job.id

    activity = await _get_activity_in_project(db, project_id, activity_id)

    # Query before adding record to avoid premature autoflush before commit() try/except
    manual_exists = (
        await db.execute(
            select(ProgressRecord.id)
            .where(
                ProgressRecord.project_id == project_id,
                ProgressRecord.activity_id == activity_id,
                ProgressRecord.source == ProgressSource.MANUAL_CONFIRMATION.value,
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    record = ProgressRecord(
        project_id=project_id,
        activity_id=activity_id,
        evidence_id=evidence_id,
        analysis_job_id=job_id,
        recorded_by_id=None,
        source=ProgressSource.AI_ESTIMATE.value,
        progress_percentage=progress_percentage,
        remaining_work_estimate=remaining_work_estimate,
        confidence_score=confidence_score,
        notes=notes,
    )
    db.add(record)

    # Preserve manager authority on Activity.progress if a manual confirmation already exists
    if manual_exists is None:
        activity.progress = progress_percentage

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if not _is_duplicate_ai_job_error(exc):
            raise
        existing = (
            await db.execute(
                select(ProgressRecord)
                .where(
                    ProgressRecord.analysis_job_id == job_id,
                    ProgressRecord.source == ProgressSource.AI_ESTIMATE.value,
                )
                .order_by(ProgressRecord.id.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is None:
            raise
        return existing

    await db.refresh(record)
    await sync_project_rag_safely(project_id)
    return record


async def list_activity_progress_history(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
    source: ProgressSource | None = None,
) -> list[ProgressRecord]:
    """List full progress history for an activity in chronological order."""
    await _verify_project_read_access(db, project_id, user)
    await _get_activity_in_project(db, project_id, activity_id)

    query = select(ProgressRecord).where(
        ProgressRecord.project_id == project_id,
        ProgressRecord.activity_id == activity_id,
    )
    if source is not None:
        query = query.where(ProgressRecord.source == source.value)
    query = query.order_by(ProgressRecord.recorded_at.asc(), ProgressRecord.id.asc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_latest_activity_progress(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
) -> ProgressRecord:
    """Return latest manager-confirmed progress when present, else latest AI estimate."""
    await _verify_project_read_access(db, project_id, user)
    await _get_activity_in_project(db, project_id, activity_id)

    manual_result = await db.execute(
        select(ProgressRecord)
        .where(
            ProgressRecord.project_id == project_id,
            ProgressRecord.activity_id == activity_id,
            ProgressRecord.source == ProgressSource.MANUAL_CONFIRMATION.value,
        )
        .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
        .limit(1)
    )
    manual_record = manual_result.scalar_one_or_none()
    if manual_record is not None:
        return manual_record

    ai_result = await db.execute(
        select(ProgressRecord)
        .where(
            ProgressRecord.project_id == project_id,
            ProgressRecord.activity_id == activity_id,
            ProgressRecord.source == ProgressSource.AI_ESTIMATE.value,
        )
        .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
        .limit(1)
    )
    record = ai_result.scalar_one_or_none()
    if record is None:
        raise ProgressRecordNotFoundError("No progress records found for this activity.")
    return record
