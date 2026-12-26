from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.analysis_result import AnalysisResult
from app.models.evidence import Evidence
from app.models.milestone import Milestone
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.schedule_upload import ScheduleUpload
from app.models.user import User, UserRole
from app.schemas.schedule import (
    ActivityComparisonItem,
    ActivityCreateRequest,
    ActivityUpdateRequest,
    MilestoneCreateRequest,
    MilestoneUpdateRequest,
    ProjectScheduleComparisonResponse,
    ScheduleUploadResponse,
)
from app.services.notification_service import notify_project_engineers
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.rag_indexing_service import sync_project_rag_safely


class ActivityNotFoundError(Exception):
    """Raised when an activity does not exist in the specified project."""


class MilestoneNotFoundError(Exception):
    """Raised when a milestone does not exist in the specified project."""


class ScheduleValidationError(Exception):
    """Raised when updated schedule fields violate date or progress rules."""


async def _get_project_or_404(db: AsyncSession, project_id: int) -> Project:
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if project is None:
        raise ProjectNotFoundError("Project not found.")
    return project


async def _verify_project_owner(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> Project:
    """Ensure the project exists and the user is its owning project_manager."""
    project = await _get_project_or_404(db, project_id)
    if user.role != UserRole.PROJECT_MANAGER.value or project.created_by_id != user.id:
        raise ProjectPermissionError("Only the owning project manager can modify this project.")
    return project


async def _verify_project_read_access(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> Project:
    """Allow access only to the owning manager or an assigned site engineer."""
    project = await _get_project_or_404(db, project_id)
    if user.role == UserRole.PROJECT_MANAGER.value:
        if project.created_by_id != user.id:
            raise ProjectPermissionError("You do not have access to this project.")
        return project

    if user.role == UserRole.SITE_ENGINEER.value:
        assignment_result = await db.execute(
            select(ProjectAssignment).where(
                ProjectAssignment.project_id == project_id,
                ProjectAssignment.engineer_id == user.id,
            )
        )
        if assignment_result.scalar_one_or_none() is None:
            raise ProjectPermissionError("You are not assigned to this project.")
        return project

    raise ProjectPermissionError("You do not have access to this project.")


async def create_activity(
    db: AsyncSession,
    project_id: int,
    user: User,
    activity_data: ActivityCreateRequest,
) -> Activity:
    """Create a new activity inside an owned project."""
    await _verify_project_owner(db, project_id, user)

    activity = Activity(
        project_id=project_id,
        name=activity_data.name,
        description=activity_data.description,
        planned_start_date=activity_data.planned_start_date,
        planned_end_date=activity_data.planned_end_date,
        progress=activity_data.progress,
        status=activity_data.status,
    )
    db.add(activity)
    await notify_project_engineers(
        db,
        project_id=project_id,
        actor_id=user.id,
        event_type="schedule_updated",
        title="New activity added",
        message=f"Activity '{activity.name}' ({activity.planned_start_date} to {activity.planned_end_date}) was added to the schedule.",
        link_path=f"/app/projects/{project_id}#schedule",
    )
    await db.commit()
    await db.refresh(activity)
    await sync_project_rag_safely(project_id)
    return activity


async def list_activities(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> list[Activity]:
    """List all activities in a project for its owner or assigned engineer."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(Activity)
        .where(Activity.project_id == project_id)
        .order_by(Activity.id.asc())
    )
    return list(result.scalars().all())


async def get_activity(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
) -> Activity:
    """Get a single activity in a project for its owner or assigned engineer."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.project_id == project_id,
        )
    )
    activity = result.scalar_one_or_none()
    if activity is None:
        raise ActivityNotFoundError("Activity not found.")
    return activity


async def update_activity(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
    activity_data: ActivityUpdateRequest,
) -> Activity:
    """Update an activity inside an owned project."""
    await _verify_project_owner(db, project_id, user)

    result = await db.execute(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.project_id == project_id,
        )
    )
    activity = result.scalar_one_or_none()
    if activity is None:
        raise ActivityNotFoundError("Activity not found.")

    updates = activity_data.model_dump(exclude_unset=True)
    duration_days = updates.pop("duration_days", None)
    new_start = updates.get("planned_start_date", activity.planned_start_date)
    if duration_days is not None and "planned_end_date" not in updates:
        updates["planned_end_date"] = new_start + timedelta(days=duration_days - 1)
    new_end = updates.get("planned_end_date", activity.planned_end_date)
    if new_end < new_start:
        raise ScheduleValidationError("planned_end_date cannot be earlier than planned_start_date.")
    if duration_days is not None and ((new_end - new_start).days + 1) != duration_days:
        raise ScheduleValidationError(
            "duration_days must match inclusive days between planned_start_date and planned_end_date."
        )

    for field_name, value in updates.items():
        setattr(activity, field_name, value)

    await notify_project_engineers(
        db,
        project_id=project_id,
        actor_id=user.id,
        event_type="schedule_updated",
        title="Activity schedule updated",
        message=f"Activity '{activity.name}' was updated ({activity.planned_start_date} to {activity.planned_end_date}).",
        link_path=f"/app/projects/{project_id}#schedule",
    )
    await db.commit()
    await db.refresh(activity)
    await sync_project_rag_safely(project_id)
    return activity


async def delete_activity(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
) -> None:
    """Delete an activity from an owned project."""
    await _verify_project_owner(db, project_id, user)

    result = await db.execute(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.project_id == project_id,
        )
    )
    activity = result.scalar_one_or_none()
    if activity is None:
        raise ActivityNotFoundError("Activity not found.")

    await db.delete(activity)
    await db.commit()
    await sync_project_rag_safely(project_id)


async def create_milestone(
    db: AsyncSession,
    project_id: int,
    user: User,
    milestone_data: MilestoneCreateRequest,
) -> Milestone:
    """Create a new milestone inside an owned project."""
    await _verify_project_owner(db, project_id, user)

    milestone = Milestone(
        project_id=project_id,
        name=milestone_data.name,
        description=milestone_data.description,
        planned_date=milestone_data.planned_date,
        actual_date=milestone_data.actual_date,
        status=milestone_data.status,
    )
    db.add(milestone)
    await notify_project_engineers(
        db,
        project_id=project_id,
        actor_id=user.id,
        event_type="schedule_updated",
        title="New milestone added",
        message=f"Milestone '{milestone.name}' (target {milestone.planned_date}) was added to the schedule.",
        link_path=f"/app/projects/{project_id}#schedule",
    )
    await db.commit()
    await db.refresh(milestone)
    await sync_project_rag_safely(project_id)
    return milestone


async def list_milestones(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> list[Milestone]:
    """List all milestones in a project for its owner or assigned engineer."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(Milestone)
        .where(Milestone.project_id == project_id)
        .order_by(Milestone.id.asc())
    )
    return list(result.scalars().all())


async def get_milestone(
    db: AsyncSession,
    project_id: int,
    milestone_id: int,
    user: User,
) -> Milestone:
    """Get a single milestone in a project for its owner or assigned engineer."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    milestone = result.scalar_one_or_none()
    if milestone is None:
        raise MilestoneNotFoundError("Milestone not found.")
    return milestone


async def update_milestone(
    db: AsyncSession,
    project_id: int,
    milestone_id: int,
    user: User,
    milestone_data: MilestoneUpdateRequest,
) -> Milestone:
    """Update a milestone inside an owned project."""
    await _verify_project_owner(db, project_id, user)

    result = await db.execute(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    milestone = result.scalar_one_or_none()
    if milestone is None:
        raise MilestoneNotFoundError("Milestone not found.")

    updates = milestone_data.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(milestone, field_name, value)

    await notify_project_engineers(
        db,
        project_id=project_id,
        actor_id=user.id,
        event_type="schedule_updated",
        title="Milestone updated",
        message=f"Milestone '{milestone.name}' (target {milestone.planned_date}) was updated.",
        link_path=f"/app/projects/{project_id}#schedule",
    )
    await db.commit()
    await db.refresh(milestone)
    await sync_project_rag_safely(project_id)
    return milestone


async def delete_milestone(
    db: AsyncSession,
    project_id: int,
    milestone_id: int,
    user: User,
) -> None:
    """Delete a milestone from an owned project."""
    await _verify_project_owner(db, project_id, user)

    result = await db.execute(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    milestone = result.scalar_one_or_none()
    if milestone is None:
        raise MilestoneNotFoundError("Milestone not found.")

    await db.delete(milestone)
    await db.commit()
    await sync_project_rag_safely(project_id)


async def get_project_schedule_comparison(
    db: AsyncSession,
    project_id: int,
    user: User,
    evaluation_date: date | None = None,
) -> ProjectScheduleComparisonResponse:
    """Compute live planned vs actual progress and delay summary for an owned project."""
    from app.services.delay_service import evaluate_activity_delay

    await _verify_project_owner(db, project_id, user)
    effective_date = evaluation_date or date.today()

    all_activities = list(
        (
            await db.execute(
                select(Activity)
                .where(Activity.project_id == project_id)
                .order_by(Activity.planned_start_date.asc(), Activity.id.asc())
            )
        )
        .scalars()
        .all()
    )
    all_milestones = list(
        (
            await db.execute(
                select(Milestone).where(Milestone.project_id == project_id)
            )
        )
        .scalars()
        .all()
    )

    current_baseline = (
        await db.execute(
            select(ScheduleUpload)
            .where(
                ScheduleUpload.project_id == project_id,
                ScheduleUpload.is_current_baseline.is_(True),
                ScheduleUpload.status == "approved",
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    latest_upload = (
        await db.execute(
            select(ScheduleUpload)
            .where(ScheduleUpload.project_id == project_id)
            .order_by(ScheduleUpload.version_number.desc(), ScheduleUpload.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    # Only the currently approved baseline drives planned-vs-actual when schedule uploads are used.
    if current_baseline is not None and current_baseline.approved_payload:
        baseline_act_names = {
            str(raw.get("name") or "").strip().lower()
            for raw in (current_baseline.approved_payload.get("activities") or [])
            if str(raw.get("name") or "").strip()
        }
        activities = (
            [act for act in all_activities if act.name.strip().lower() in baseline_act_names]
            if baseline_act_names
            else all_activities
        )
        baseline_ms_names = {
            str(raw.get("name") or "").strip().lower()
            for raw in (current_baseline.approved_payload.get("milestones") or [])
            if str(raw.get("name") or "").strip()
        }
        milestones = (
            [ms for ms in all_milestones if ms.name.strip().lower() in baseline_ms_names]
            if baseline_ms_names
            else []
        )
    else:
        activities = all_activities
        milestones = all_milestones

    progress_rows = list(
        (
            await db.execute(
                select(ProgressRecord)
                .where(ProgressRecord.project_id == project_id)
                .order_by(ProgressRecord.recorded_at.desc(), ProgressRecord.id.desc())
            )
        )
        .scalars()
        .all()
    )
    latest_manual_by_act: dict[int, ProgressRecord] = {}
    latest_ai_by_act: dict[int, ProgressRecord] = {}
    for rec in progress_rows:
        if rec.source == "manual_confirmation" and rec.activity_id not in latest_manual_by_act:
            latest_manual_by_act[rec.activity_id] = rec
        elif rec.source == "ai_estimate" and rec.activity_id not in latest_ai_by_act:
            latest_ai_by_act[rec.activity_id] = rec

    evidence_counts = dict(
        (
            await db.execute(
                select(Evidence.activity_id, func.count(Evidence.id))
                .where(Evidence.project_id == project_id)
                .group_by(Evidence.activity_id)
            )
        ).all()
    )
    analysis_counts = dict(
        (
            await db.execute(
                select(AnalysisResult.activity_id, func.count(AnalysisResult.id))
                .where(
                    AnalysisResult.project_id == project_id,
                    AnalysisResult.activity_id.is_not(None),
                )
                .group_by(AnalysisResult.activity_id)
            )
        ).all()
    )

    items: list[ActivityComparisonItem] = []
    counts = {
        "completed": 0,
        "on_track": 0,
        "at_risk": 0,
        "delayed": 0,
        "not_yet_due": 0,
    }
    weighted_planned_sum = 0.0
    weighted_actual_sum = 0.0
    total_weight = 0
    max_delay_days = 0

    for act in activities:
        manual_rec = latest_manual_by_act.get(act.id)
        ai_rec = latest_ai_by_act.get(act.id)
        approved_ai_rec = (
            ai_rec
            if ai_rec is not None and ai_rec.approval_status in ("approved", "corrected")
            else None
        )
        authoritative_rec = manual_rec or approved_ai_rec
        progress_source = (
            "manual_confirmation"
            if manual_rec is not None
            else ("ai_estimate" if approved_ai_rec is not None else "activity_progress")
        )

        eval_res = evaluate_activity_delay(act, authoritative_rec, effective_date)
        duration_days = max((act.planned_end_date - act.planned_start_date).days + 1, 1)

        if eval_res.actual_progress >= 100.0 or act.status == "completed":
            comp_status = "completed"
            variance_days = 0
        else:
            comp_status = eval_res.status.value
            variance_days = eval_res.variance_days

        counts[comp_status] += 1
        max_delay_days = max(max_delay_days, variance_days)
        weighted_planned_sum += eval_res.expected_progress * duration_days
        weighted_actual_sum += eval_res.actual_progress * duration_days
        total_weight += duration_days

        items.append(
            ActivityComparisonItem(
                activity_id=act.id,
                name=act.name,
                description=act.description,
                planned_start_date=act.planned_start_date,
                planned_end_date=act.planned_end_date,
                duration_days=duration_days,
                activity_status=act.status,
                expected_progress=eval_res.expected_progress,
                actual_progress=eval_res.actual_progress,
                progress_source=progress_source,
                manager_confirmed_progress=(
                    float(manual_rec.progress_percentage) if manual_rec is not None else None
                ),
                ai_estimated_progress=(
                    float(ai_rec.progress_percentage) if ai_rec is not None else None
                ),
                ai_approval_status=(ai_rec.approval_status if ai_rec is not None else None),
                ai_confidence=(
                    float(ai_rec.confidence_score)
                    if ai_rec is not None and ai_rec.confidence_score is not None
                    else None
                ),
                progress_gap=eval_res.progress_gap,
                variance_days=variance_days,
                comparison_status=comp_status,
                evidence_count=int(evidence_counts.get(act.id, 0)),
                analysis_count=int(analysis_counts.get(act.id, 0)),
                explanation=eval_res.explanation,
            )
        )

    overall_planned = round(weighted_planned_sum / total_weight, 2) if total_weight else 0.0
    overall_actual = round(weighted_actual_sum / total_weight, 2) if total_weight else 0.0
    overall_gap = round(overall_planned - overall_actual, 2)

    completed_ms = sum(
        1 for ms in milestones if ms.status == "completed" or ms.actual_date is not None
    )
    overdue_ms = sum(
        1
        for ms in milestones
        if ms.status != "completed"
        and ms.actual_date is None
        and ms.planned_date < effective_date
    )

    return ProjectScheduleComparisonResponse(
        project_id=project_id,
        evaluation_date=effective_date,
        total_activities=len(activities),
        completed_activities=counts["completed"],
        on_track_activities=counts["on_track"],
        at_risk_activities=counts["at_risk"],
        delayed_activities=counts["delayed"],
        not_yet_due_activities=counts["not_yet_due"],
        overall_planned_progress=overall_planned,
        overall_actual_progress=overall_actual,
        overall_progress_gap=overall_gap,
        max_delay_days=max_delay_days,
        total_milestones=len(milestones),
        completed_milestones=completed_ms,
        overdue_milestones=overdue_ms,
        baseline_approved=(
            current_baseline is not None
            or (latest_upload is None and bool(activities))
        ),
        current_baseline_version=(
            ScheduleUploadResponse.model_validate(current_baseline)
            if current_baseline is not None
            else None
        ),
        latest_schedule_upload=(
            ScheduleUploadResponse.model_validate(latest_upload)
            if latest_upload is not None
            else None
        ),
        activities=items,
    )
