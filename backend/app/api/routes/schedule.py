from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.schedule import (
    ActivityCreateRequest,
    ActivityResponse,
    ActivityUpdateRequest,
    MilestoneCreateRequest,
    MilestoneResponse,
    MilestoneUpdateRequest,
)
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import (
    ActivityNotFoundError,
    MilestoneNotFoundError,
    ScheduleValidationError,
    create_activity,
    create_milestone,
    delete_activity,
    delete_milestone,
    get_activity,
    get_milestone,
    list_activities,
    list_milestones,
    update_activity,
    update_milestone,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Schedule"])


def _handle_schedule_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (ProjectNotFoundError, ActivityNotFoundError, MilestoneNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ScheduleValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/activities",
    response_model=ActivityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_project_activity(
    project_id: int,
    activity_data: ActivityCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ActivityResponse:
    """Create an activity within an owned project."""
    try:
        activity = await create_activity(db, project_id, current_user, activity_data)
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc
    return ActivityResponse.model_validate(activity)


@router.get("/activities", response_model=list[ActivityResponse])
async def list_project_activities(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ActivityResponse]:
    """List activities for an owned or assigned project."""
    try:
        activities = await list_activities(db, project_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc
    return [ActivityResponse.model_validate(item) for item in activities]


@router.get("/activities/{activity_id}", response_model=ActivityResponse)
async def get_project_activity(
    project_id: int,
    activity_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ActivityResponse:
    """Get one activity for an owned or assigned project."""
    try:
        activity = await get_activity(db, project_id, activity_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, ActivityNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return ActivityResponse.model_validate(activity)


@router.patch("/activities/{activity_id}", response_model=ActivityResponse)
async def update_project_activity(
    project_id: int,
    activity_id: int,
    activity_data: ActivityUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ActivityResponse:
    """Update an activity within an owned project."""
    try:
        activity = await update_activity(
            db, project_id, activity_id, current_user, activity_data
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        ScheduleValidationError,
    ) as exc:
        raise _handle_schedule_error(exc) from exc
    return ActivityResponse.model_validate(activity)


@router.delete("/activities/{activity_id}")
async def delete_project_activity(
    project_id: int,
    activity_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete an activity from an owned project."""
    try:
        await delete_activity(db, project_id, activity_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, ActivityNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return {"detail": "Activity deleted."}


@router.post(
    "/milestones",
    response_model=MilestoneResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_project_milestone(
    project_id: int,
    milestone_data: MilestoneCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MilestoneResponse:
    """Create a milestone within an owned project."""
    try:
        milestone = await create_milestone(db, project_id, current_user, milestone_data)
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc
    return MilestoneResponse.model_validate(milestone)


@router.get("/milestones", response_model=list[MilestoneResponse])
async def list_project_milestones(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MilestoneResponse]:
    """List milestones for an owned or assigned project."""
    try:
        milestones = await list_milestones(db, project_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc
    return [MilestoneResponse.model_validate(item) for item in milestones]


@router.get("/milestones/{milestone_id}", response_model=MilestoneResponse)
async def get_project_milestone(
    project_id: int,
    milestone_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MilestoneResponse:
    """Get one milestone for an owned or assigned project."""
    try:
        milestone = await get_milestone(db, project_id, milestone_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, MilestoneNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return MilestoneResponse.model_validate(milestone)


@router.patch("/milestones/{milestone_id}", response_model=MilestoneResponse)
async def update_project_milestone(
    project_id: int,
    milestone_id: int,
    milestone_data: MilestoneUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MilestoneResponse:
    """Update a milestone within an owned project."""
    try:
        milestone = await update_milestone(
            db, project_id, milestone_id, current_user, milestone_data
        )
    except (ProjectNotFoundError, ProjectPermissionError, MilestoneNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return MilestoneResponse.model_validate(milestone)


@router.delete("/milestones/{milestone_id}")
async def delete_project_milestone(
    project_id: int,
    milestone_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete a milestone from an owned project."""
    try:
        await delete_milestone(db, project_id, milestone_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, MilestoneNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return {"detail": "Milestone deleted."}
