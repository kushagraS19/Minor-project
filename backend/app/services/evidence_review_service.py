from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.evidence import Evidence
from app.models.evidence_review import EvidenceReviewEvent
from app.models.user import User, UserRole
from app.schemas.evidence import (
    EvidenceAiAdvisory,
    EvidenceReviewActionType,
    EvidenceReviewStatus,
)
from app.services.evidence_service import (
    ActivityNotInProjectError,
    EvidenceNotFoundError,
    get_evidence_by_id,
)
from app.services.notification_service import create_notification
from app.services.rag_indexing_service import sync_project_rag_safely
from app.services.schedule_service import _verify_project_owner

_COMPONENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "foundations": ("foundation", "footing", "excavation", "piling", "pile"),
    "columns": ("column", "pillar", "pier"),
    "beams": ("beam", "lintel", "girder"),
    "slabs": ("slab", "deck", "roof"),
    "brickwork": ("brick", "masonry", "blockwork", "wall"),
    "plastering": ("plaster", "render", "stucco"),
    "finishing": ("finish", "paint", "tile", "flooring", "facade"),
}


class EvidenceReassignmentError(ValueError):
    """Raised when evidence reassignment is invalid (e.g., same target activity)."""


def compute_advisory_mismatch(
    activity: Activity | None,
    analysis_payload: dict[str, Any] | None,
) -> EvidenceAiAdvisory:
    """Compute a strictly advisory AI mismatch signal between activity and vision output."""
    if not isinstance(analysis_payload, dict):
        return EvidenceAiAdvisory(
            has_analysis=False,
            mismatch_detected=False,
            advisory_note="No vision analysis result recorded yet. Advisory only.",
        )

    raw_stage = analysis_payload.get("observed_stage")
    observed_stage = str(raw_stage) if raw_stage else None
    raw_components = analysis_payload.get("detected_components") or []
    detected_components: list[str] = []
    if isinstance(raw_components, list):
        for item in raw_components:
            if isinstance(item, dict) and item.get("component"):
                detected_components.append(str(item["component"]))
            elif isinstance(item, str) and item.strip():
                detected_components.append(item.strip())

    raw_conf = analysis_payload.get("overall_confidence")
    overall_confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) else None

    if activity is None:
        return EvidenceAiAdvisory(
            has_analysis=True,
            mismatch_detected=False,
            advisory_note="Vision analysis available; activity metadata unavailable. Advisory only.",
            observed_stage=observed_stage,
            detected_components=detected_components,
            overall_confidence=overall_confidence,
        )

    activity_text = f"{activity.name} {activity.description or ''}".lower()
    expected_components = {
        comp
        for comp, keywords in _COMPONENT_KEYWORDS.items()
        if any(kw in activity_text for kw in keywords)
    }
    observed_norm = {comp.strip().lower() for comp in detected_components if comp.strip()}

    if expected_components and observed_norm and expected_components.isdisjoint(observed_norm):
        expected_label = ", ".join(sorted(expected_components))
        observed_label = ", ".join(sorted(observed_norm))
        return EvidenceAiAdvisory(
            has_analysis=True,
            mismatch_detected=True,
            advisory_note=(
                f"Advisory mismatch: activity references [{expected_label}] while vision analysis "
                f"detected [{observed_label}]. Final review decision remains with the manager."
            ),
            observed_stage=observed_stage,
            detected_components=detected_components,
            overall_confidence=overall_confidence,
        )

    return EvidenceAiAdvisory(
        has_analysis=True,
        mismatch_detected=False,
        advisory_note="No AI activity mismatch flagged. Advisory only.",
        observed_stage=observed_stage,
        detected_components=detected_components,
        overall_confidence=overall_confidence,
    )


async def _get_latest_analysis_payload_for_evidence(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
) -> dict[str, Any] | None:
    rows = (
        await db.execute(
            select(AnalysisResult)
            .where(AnalysisResult.project_id == project_id)
            .order_by(AnalysisResult.id.desc())
        )
    ).scalars().all()
    for row in rows:
        if isinstance(row.result, dict) and row.result.get("evidence_id") == evidence_id:
            return row.result
    return None


async def _get_project_evidence_or_404(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
) -> Evidence:
    evidence = (
        await db.execute(
            select(Evidence).where(
                Evidence.id == evidence_id,
                Evidence.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Evidence record not found.")
    return evidence


async def review_evidence(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
    review_status: EvidenceReviewStatus,
    review_notes: str | None = None,
) -> tuple[Evidence, EvidenceReviewEvent, EvidenceAiAdvisory]:
    """Allow only the owning project manager to review evidence and record audit history."""
    await _verify_project_owner(db, project_id, user)
    evidence = await _get_project_evidence_or_404(db, project_id, evidence_id)
    activity = (
        await db.execute(
            select(Activity).where(
                Activity.id == evidence.activity_id,
                Activity.project_id == project_id,
            )
        )
    ).scalar_one_or_none()

    analysis_payload = await _get_latest_analysis_payload_for_evidence(
        db, project_id, evidence_id
    )
    advisory = compute_advisory_mismatch(activity, analysis_payload)

    now = datetime.now(timezone.utc)
    previous_status = evidence.review_status
    evidence.review_status = review_status.value
    evidence.review_notes = review_notes
    evidence.reviewed_by_id = user.id
    evidence.reviewed_at = now

    event = EvidenceReviewEvent(
        evidence_id=evidence.id,
        project_id=project_id,
        action_type=EvidenceReviewActionType.REVIEW.value,
        previous_review_status=previous_status,
        new_review_status=review_status.value,
        previous_activity_id=evidence.activity_id,
        new_activity_id=evidence.activity_id,
        notes=review_notes,
        ai_advisory=advisory.model_dump(),
        acted_by_id=user.id,
        created_at=now,
    )
    db.add(event)
    review_titles = {
        EvidenceReviewStatus.APPROVED: "Evidence approved",
        EvidenceReviewStatus.FLAGGED: "Evidence flagged for review",
        EvidenceReviewStatus.REUPLOAD_REQUESTED: "Evidence re-upload requested",
    }
    note_suffix = (
        f" Note: {review_notes.strip()[:200]}"
        if review_notes and review_notes.strip()
        else ""
    )
    create_notification(
        db,
        recipient_id=evidence.uploaded_by_id,
        actor_id=user.id,
        project_id=project_id,
        event_type=f"evidence_{review_status.value}",
        title=review_titles.get(review_status, "Evidence review updated"),
        message=(
            f"Evidence '{evidence.original_filename}' was marked "
            f"{review_status.value.replace('_', ' ')}.{note_suffix}"
        ),
        link_path=f"/app/evidence?projectId={project_id}",
    )
    await db.commit()
    await db.refresh(evidence)
    await db.refresh(event)
    await sync_project_rag_safely(project_id)
    return evidence, event, advisory


async def reassign_evidence_activity(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
    target_activity_id: int,
    notes: str | None = None,
) -> tuple[Evidence, EvidenceReviewEvent, EvidenceAiAdvisory]:
    """Allow only the owning project manager to reassign evidence within the same project."""
    await _verify_project_owner(db, project_id, user)
    evidence = await _get_project_evidence_or_404(db, project_id, evidence_id)

    target_activity = (
        await db.execute(
            select(Activity).where(
                Activity.id == target_activity_id,
                Activity.project_id == project_id,
            )
        )
    ).scalar_one_or_none()
    if target_activity is None:
        raise ActivityNotInProjectError("Target activity not found in this project.")

    if evidence.activity_id == target_activity.id:
        raise EvidenceReassignmentError(
            "Evidence is already assigned to the specified activity."
        )

    analysis_payload = await _get_latest_analysis_payload_for_evidence(
        db, project_id, evidence_id
    )
    advisory = compute_advisory_mismatch(target_activity, analysis_payload)

    now = datetime.now(timezone.utc)
    previous_activity_id = evidence.activity_id
    evidence.activity_id = target_activity.id

    # Keep non-completed analysis jobs aligned with the reassigned activity
    jobs = (
        await db.execute(
            select(AnalysisJob).where(
                AnalysisJob.evidence_id == evidence.id,
                AnalysisJob.project_id == project_id,
                AnalysisJob.status.in_(("pending", "processing")),
            )
        )
    ).scalars().all()
    for job in jobs:
        job.activity_id = target_activity.id

    event = EvidenceReviewEvent(
        evidence_id=evidence.id,
        project_id=project_id,
        action_type=EvidenceReviewActionType.REASSIGN_ACTIVITY.value,
        previous_review_status=evidence.review_status,
        new_review_status=evidence.review_status,
        previous_activity_id=previous_activity_id,
        new_activity_id=target_activity.id,
        notes=notes,
        ai_advisory=advisory.model_dump(),
        acted_by_id=user.id,
        created_at=now,
    )
    db.add(event)
    create_notification(
        db,
        recipient_id=evidence.uploaded_by_id,
        actor_id=user.id,
        project_id=project_id,
        event_type="evidence_reassigned",
        title="Evidence activity reassigned",
        message=(
            f"Evidence '{evidence.original_filename}' was reassigned "
            f"to activity '{target_activity.name}'."
        ),
        link_path=f"/app/evidence?projectId={project_id}",
    )
    await db.commit()
    await db.refresh(evidence)
    await db.refresh(event)
    await sync_project_rag_safely(project_id)
    return evidence, event, advisory


async def get_evidence_review_history(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
) -> tuple[Evidence, EvidenceAiAdvisory | None, list[EvidenceReviewEvent]]:
    """Return review feedback and audit history for owning managers or the uploading engineer."""
    evidence = await get_evidence_by_id(db, project_id, evidence_id, user)

    events = list(
        (
            await db.execute(
                select(EvidenceReviewEvent)
                .where(
                    EvidenceReviewEvent.evidence_id == evidence.id,
                    EvidenceReviewEvent.project_id == project_id,
                )
                .order_by(
                    EvidenceReviewEvent.created_at.asc(),
                    EvidenceReviewEvent.id.asc(),
                )
            )
        )
        .scalars()
        .all()
    )

    advisory: EvidenceAiAdvisory | None = None
    if user.role == UserRole.PROJECT_MANAGER.value:
        activity = (
            await db.execute(
                select(Activity).where(
                    Activity.id == evidence.activity_id,
                    Activity.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        analysis_payload = await _get_latest_analysis_payload_for_evidence(
            db, project_id, evidence.id
        )
        advisory = compute_advisory_mismatch(activity, analysis_payload)

    return evidence, advisory, events
