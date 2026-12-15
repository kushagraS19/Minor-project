from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.milestone import Milestone
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.schemas.schedule import (
    ActivityCreateRequest,
    ActivityUpdateRequest,
    MilestoneCreateRequest,
    MilestoneUpdateRequest,
)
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
    new_start = updates.get("planned_start_date", activity.planned_start_date)
    new_end = updates.get("planned_end_date", activity.planned_end_date)
    if new_end < new_start:
        raise ScheduleValidationError("planned_end_date cannot be earlier than planned_start_date.")

    for field_name, value in updates.items():
        setattr(activity, field_name, value)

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
