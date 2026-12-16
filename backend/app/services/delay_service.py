from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.delay_assessment import DelayAssessment
from app.models.progress_record import ProgressRecord
from app.models.schedule_upload import ScheduleUpload
from app.models.user import User
from app.schemas.delay import DelayAssessmentResponse, DelayStatus
from app.services.rag_indexing_service import sync_project_rag_safely
from app.services.schedule_service import (
    ActivityNotFoundError,
    _verify_project_owner,
)

ON_TRACK_MAX_GAP_PERCENT = 5.0
AT_RISK_MAX_GAP_PERCENT = 15.0


class DelayAssessmentNotFoundError(Exception):
    """Raised when no delay assessment exists for the specified activity."""


@dataclass
class DelayEvaluationResult:
    """Computed rule-based delay metrics before/alongside persistence."""

    expected_progress: float
    actual_progress: float
    progress_gap: float
    variance_days: int
    status: DelayStatus
    explanation: str


def calculate_expected_progress(
    planned_start_date: date,
    planned_end_date: date,
    evaluation_date: date,
) -> float:
    """Calculate linear expected schedule progress (%) for the given date."""
    if evaluation_date < planned_start_date:
        return 0.0
    if evaluation_date >= planned_end_date:
        return 100.0

    total_days = (planned_end_date - planned_start_date).days
    elapsed_days = (evaluation_date - planned_start_date).days
    return round((elapsed_days / total_days) * 100.0, 2)


def evaluate_activity_delay(
    activity: Activity,
    latest_progress_record: ProgressRecord | None,
    evaluation_date: date,
) -> DelayEvaluationResult:
    """Compare activity schedule against actual progress using deterministic rules."""
    expected_progress = calculate_expected_progress(
        activity.planned_start_date,
        activity.planned_end_date,
        evaluation_date,
    )

    if latest_progress_record is not None:
        actual_progress = float(latest_progress_record.progress_percentage)
        progress_source = (
            f"latest ProgressRecord (#{latest_progress_record.id}, "
            f"source={latest_progress_record.source})"
        )
    else:
        actual_progress = float(activity.progress)
        progress_source = (
            f"Activity.progress fallback ({actual_progress:.1f}%; no ProgressRecord recorded)"
        )

    progress_gap = round(expected_progress - actual_progress, 2)

    if actual_progress >= 100.0:
        status = DelayStatus.ON_TRACK
        variance_days = 0
    elif evaluation_date < activity.planned_start_date:
        status = DelayStatus.NOT_YET_DUE
        variance_days = 0
    elif evaluation_date > activity.planned_end_date:
        status = DelayStatus.DELAYED
        variance_days = (evaluation_date - activity.planned_end_date).days
    elif progress_gap > AT_RISK_MAX_GAP_PERCENT:
        status = DelayStatus.DELAYED
        duration_days = max((activity.planned_end_date - activity.planned_start_date).days, 1)
        variance_days = max(round((progress_gap / 100.0) * duration_days), 0)
    elif progress_gap > ON_TRACK_MAX_GAP_PERCENT:
        status = DelayStatus.AT_RISK
        duration_days = max((activity.planned_end_date - activity.planned_start_date).days, 1)
        variance_days = max(round((progress_gap / 100.0) * duration_days), 0)
    else:
        status = DelayStatus.ON_TRACK
        variance_days = 0

    explanation = (
        f"Evaluated on {evaluation_date.isoformat()} using {progress_source}. "
        f"Expected progress: {expected_progress:.2f}%, actual progress: {actual_progress:.2f}%, "
        f"gap: {progress_gap:.2f}%, variance: {variance_days} day(s), status: {status.value}."
    )

    return DelayEvaluationResult(
        expected_progress=expected_progress,
        actual_progress=actual_progress,
        progress_gap=progress_gap,
        variance_days=variance_days,
        status=status,
        explanation=explanation,
    )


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


async def _get_latest_progress_record(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
) -> ProgressRecord | None:
    """Select authoritative approved progress record (manual confirmation or approved AI)."""
    manual_result = await db.execute(
        select(ProgressRecord)
        .where(
            ProgressRecord.project_id == project_id,
            ProgressRecord.activity_id == activity_id,
            ProgressRecord.source == "manual_confirmation",
        )
        .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
        .limit(1)
    )
    manual_record = manual_result.scalar_one_or_none()
    if manual_record is not None:
        return manual_record

    fallback_result = await db.execute(
        select(ProgressRecord)
        .where(
            ProgressRecord.project_id == project_id,
            ProgressRecord.activity_id == activity_id,
            or_(
                ProgressRecord.source == "manual_confirmation",
                ProgressRecord.approval_status.in_(("approved", "corrected")),
            ),
        )
        .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
        .limit(1)
    )
    return fallback_result.scalar_one_or_none()


def _to_response(
    assessment: DelayAssessment,
    evaluation: DelayEvaluationResult | None = None,
) -> DelayAssessmentResponse:
    response = DelayAssessmentResponse.model_validate(assessment)
    if evaluation is not None:
        response.expected_progress = evaluation.expected_progress
        response.actual_progress = evaluation.actual_progress
        response.progress_gap = evaluation.progress_gap
    return response


async def _get_current_baseline_id(db: AsyncSession, project_id: int) -> int | None:
    return (
        await db.execute(
            select(ScheduleUpload.id)
            .where(
                ScheduleUpload.project_id == project_id,
                ScheduleUpload.is_current_baseline.is_(True),
                ScheduleUpload.status == "approved",
            )
            .limit(1)
        )
    ).scalar_one_or_none()


async def assess_activity_delay(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
    evaluation_date: date | None = None,
) -> DelayAssessmentResponse:
    """Evaluate one project activity and persist a new DelayAssessment record."""
    await _verify_project_owner(db, project_id, user)
    activity = await _get_activity_in_project(db, project_id, activity_id)

    effective_date = evaluation_date or date.today()
    latest_record = await _get_latest_progress_record(db, project_id, activity.id)
    evaluation = evaluate_activity_delay(activity, latest_record, effective_date)
    baseline_id = await _get_current_baseline_id(db, project_id)

    assessment = DelayAssessment(
        project_id=project_id,
        activity_id=activity.id,
        schedule_version_id=baseline_id,
        variance_days=evaluation.variance_days,
        status=evaluation.status.value,
        explanation=evaluation.explanation,
    )
    db.add(assessment)
    await db.commit()
    await db.refresh(assessment)
    await sync_project_rag_safely(project_id)
    return _to_response(assessment, evaluation)


async def assess_project_delays(
    db: AsyncSession,
    project_id: int,
    user: User,
    evaluation_date: date | None = None,
) -> list[DelayAssessmentResponse]:
    """Evaluate all activities in an owned project and persist DelayAssessment records."""
    await _verify_project_owner(db, project_id, user)

    activities_result = await db.execute(
        select(Activity)
        .where(Activity.project_id == project_id)
        .order_by(Activity.id.asc())
    )
    activities = list(activities_result.scalars().all())
    if not activities:
        return []

    effective_date = evaluation_date or date.today()
    baseline_id = await _get_current_baseline_id(db, project_id)
    created_pairs: list[tuple[DelayAssessment, DelayEvaluationResult]] = []

    for activity in activities:
        latest_record = await _get_latest_progress_record(db, project_id, activity.id)
        evaluation = evaluate_activity_delay(activity, latest_record, effective_date)
        assessment = DelayAssessment(
            project_id=project_id,
            activity_id=activity.id,
            schedule_version_id=baseline_id,
            variance_days=evaluation.variance_days,
            status=evaluation.status.value,
            explanation=evaluation.explanation,
        )
        db.add(assessment)
        created_pairs.append((assessment, evaluation))

    await db.commit()
    for assessment, _ in created_pairs:
        await db.refresh(assessment)

    await sync_project_rag_safely(project_id)
    return [_to_response(assessment, evaluation) for assessment, evaluation in created_pairs]


async def list_project_delay_assessments(
    db: AsyncSession,
    project_id: int,
    user: User,
    activity_id: int | None = None,
    status: DelayStatus | None = None,
) -> list[DelayAssessment]:
    """List delay assessments for a project owned by the authenticated manager."""
    await _verify_project_owner(db, project_id, user)

    query = select(DelayAssessment).where(DelayAssessment.project_id == project_id)
    if activity_id is not None:
        query = query.where(DelayAssessment.activity_id == activity_id)
    if status is not None:
        query = query.where(DelayAssessment.status == status.value)
    query = query.order_by(DelayAssessment.assessed_at.asc(), DelayAssessment.id.asc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_latest_activity_delay_assessment(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
) -> DelayAssessment:
    """Return the most recent delay assessment for an activity in an owned project."""
    await _verify_project_owner(db, project_id, user)
    await _get_activity_in_project(db, project_id, activity_id)

    result = await db.execute(
        select(DelayAssessment)
        .where(
            DelayAssessment.project_id == project_id,
            DelayAssessment.activity_id == activity_id,
        )
        .order_by(DelayAssessment.assessed_at.desc(), DelayAssessment.id.desc())
        .limit(1)
    )
    assessment = result.scalar_one_or_none()
    if assessment is None:
        raise DelayAssessmentNotFoundError("No delay assessment found for this activity.")
    return assessment
