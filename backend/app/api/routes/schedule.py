from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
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
    ProjectScheduleComparisonResponse,
    ScheduleUploadApproveRequest,
    ScheduleUploadDraftUpdateRequest,
    ScheduleUploadResponse,
    ScheduleVersionComparisonResponse,
)
from app.services import ai_factory
from app.services.ai_providers import BaseLLMProvider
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
    get_project_schedule_comparison,
    list_activities,
    list_milestones,
    update_activity,
    update_milestone,
)
from app.services.schedule_upload_service import (
    InvalidScheduleFileError,
    ScheduleExtractionUnavailableError,
    ScheduleUploadNotFoundError,
    ScheduleUploadStateError,
    approve_schedule_upload,
    compare_schedule_versions,
    get_schedule_version,
    list_schedule_uploads,
    reject_schedule_upload,
    update_schedule_upload_draft,
    upload_and_extract_schedule,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Schedule"])


def get_schedule_llm_provider() -> BaseLLMProvider:
    """Dependency providing the configured LLM provider for schedule extraction."""
    return ai_factory.get_llm_provider()


def _handle_schedule_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (
            ProjectNotFoundError,
            ActivityNotFoundError,
            MilestoneNotFoundError,
            ScheduleUploadNotFoundError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ScheduleExtractionUnavailableError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, ScheduleValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, (InvalidScheduleFileError, ScheduleUploadStateError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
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


@router.get("/schedule/comparison", response_model=ProjectScheduleComparisonResponse)
async def get_schedule_planned_vs_actual_comparison(
    project_id: int,
    evaluation_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectScheduleComparisonResponse:
    """Return planned vs actual activity progress and project delay summary (owning manager only)."""
    try:
        return await get_project_schedule_comparison(
            db, project_id, current_user, evaluation_date=evaluation_date
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc


@router.post(
    "/schedule/upload",
    response_model=ScheduleUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_project_schedule_file(
    project_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm_provider: BaseLLMProvider = Depends(get_schedule_llm_provider),
) -> ScheduleUploadResponse:
    """Upload a PDF/XLSX/CSV schedule and extract an editable preview (unapproved until confirmed)."""
    try:
        upload = await upload_and_extract_schedule(
            db=db,
            project_id=project_id,
            user=current_user,
            file=file,
            llm_provider=llm_provider,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        InvalidScheduleFileError,
        ScheduleExtractionUnavailableError,
    ) as exc:
        raise _handle_schedule_error(exc) from exc
    return ScheduleUploadResponse.model_validate(upload)


@router.get("/schedule/uploads", response_model=list[ScheduleUploadResponse])
async def list_project_schedule_uploads(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ScheduleUploadResponse]:
    """List uploaded schedules and approval statuses for an owned project."""
    try:
        uploads = await list_schedule_uploads(db, project_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_schedule_error(exc) from exc
    return [ScheduleUploadResponse.model_validate(item) for item in uploads]


@router.get(
    "/schedule/versions/compare",
    response_model=ScheduleVersionComparisonResponse,
)
async def compare_project_schedule_versions(
    project_id: int,
    base_version_id: int = Query(..., gt=0),
    target_version_id: int = Query(..., gt=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduleVersionComparisonResponse:
    """Compare two schedule versions for an owned project."""
    try:
        return await compare_schedule_versions(
            db, project_id, base_version_id, target_version_id, current_user
        )
    except (ProjectNotFoundError, ProjectPermissionError, ScheduleUploadNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc


@router.get("/schedule/versions/{upload_id}", response_model=ScheduleUploadResponse)
async def get_project_schedule_version(
    project_id: int,
    upload_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduleUploadResponse:
    """Retrieve a specific immutable schedule version (owning manager only)."""
    try:
        upload = await get_schedule_version(db, project_id, upload_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, ScheduleUploadNotFoundError) as exc:
        raise _handle_schedule_error(exc) from exc
    return ScheduleUploadResponse.model_validate(upload)


@router.patch("/schedule/uploads/{upload_id}", response_model=ScheduleUploadResponse)
async def edit_project_schedule_draft(
    project_id: int,
    upload_id: int,
    payload: ScheduleUploadDraftUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduleUploadResponse:
    """Save manager edits to an unapproved schedule extraction preview."""
    try:
        upload = await update_schedule_upload_draft(
            db, project_id, upload_id, current_user, payload
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ScheduleUploadNotFoundError,
        ScheduleUploadStateError,
    ) as exc:
        raise _handle_schedule_error(exc) from exc
    return ScheduleUploadResponse.model_validate(upload)


@router.post("/schedule/uploads/{upload_id}/approve", response_model=ScheduleUploadResponse)
async def approve_project_schedule_upload(
    project_id: int,
    upload_id: int,
    payload: ScheduleUploadApproveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduleUploadResponse:
    """Confirm manager-reviewed schedule and save activities & milestones as planned baseline."""
    try:
        upload = await approve_schedule_upload(
            db, project_id, upload_id, current_user, payload
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ScheduleUploadNotFoundError,
        ScheduleUploadStateError,
    ) as exc:
        raise _handle_schedule_error(exc) from exc
    return ScheduleUploadResponse.model_validate(upload)


@router.post("/schedule/uploads/{upload_id}/reject", response_model=ScheduleUploadResponse)
async def reject_project_schedule_upload(
    project_id: int,
    upload_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduleUploadResponse:
    """Discard an unapproved schedule extraction without affecting the project baseline."""
    try:
        upload = await reject_schedule_upload(db, project_id, upload_id, current_user)
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ScheduleUploadNotFoundError,
        ScheduleUploadStateError,
    ) as exc:
        raise _handle_schedule_error(exc) from exc
    return ScheduleUploadResponse.model_validate(upload)
