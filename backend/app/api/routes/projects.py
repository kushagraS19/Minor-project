from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    get_current_user,
    require_project_manager,
    require_site_engineer,
)
from app.db.database import get_db
from app.models.user import User
from app.schemas.project import (
    AssignedEngineerResponse,
    ProjectAssignmentCreateRequest,
    ProjectAssignmentDetailResponse,
    ProjectAssignmentResponse,
    ProjectCreateRequest,
    ProjectLocationUpdateRequest,
    ProjectResponse,
    ProjectUpdateRequest,
)
from app.services.project_service import (
    AssignmentAlreadyExistsError,
    AssignmentNotFoundError,
    EngineerNotFoundError,
    InvalidEngineerRoleError,
    ProjectNotFoundError,
    ProjectPermissionError,
    ProjectValidationError,
    assign_engineer_to_project,
    create_project,
    delete_project,
    get_project_by_id,
    list_assigned_projects,
    list_owned_projects,
    list_project_assignments,
    list_site_engineers,
    remove_engineer_from_project,
    update_project,
    update_project_location,
)

router = APIRouter(prefix="/api/projects", tags=["Projects"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_new_project(
    project_data: ProjectCreateRequest,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Create a new project owned by the authenticated project manager."""
    project = await create_project(db, current_manager.id, project_data)
    return ProjectResponse.model_validate(project)


@router.get("", response_model=list[ProjectResponse])
async def get_owned_projects(
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectResponse]:
    """List projects owned by the authenticated project manager."""
    projects = await list_owned_projects(db, current_manager.id)
    return [ProjectResponse.model_validate(project) for project in projects]


@router.get("/assigned", response_model=list[ProjectResponse])
async def get_assigned_projects(
    current_engineer: User = Depends(require_site_engineer),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectResponse]:
    """List projects assigned to the authenticated site engineer."""
    projects = await list_assigned_projects(db, current_engineer.id)
    return [ProjectResponse.model_validate(project) for project in projects]


@router.get("/engineers", response_model=list[AssignedEngineerResponse])
async def get_available_site_engineers(
    search: str | None = Query(default=None, max_length=100),
    _current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> list[AssignedEngineerResponse]:
    """List registered site engineers so project managers can assign them safely."""
    engineers = await list_site_engineers(db, search=search)
    return [AssignedEngineerResponse.model_validate(eng) for eng in engineers]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project_detail(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Retrieve a single project for its owning manager or an assigned site engineer."""
    try:
        project = await get_project_by_id(db, project_id, current_user)
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def edit_project(
    project_id: int,
    project_data: ProjectUpdateRequest,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Partially update editable fields of an owned project."""
    try:
        project = await update_project(
            db,
            project_id=project_id,
            manager_id=current_manager.id,
            project_data=project_data,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ProjectValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return ProjectResponse.model_validate(project)


@router.delete("/{project_id}")
async def remove_project(
    project_id: int,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete an owned project and its dependent project records."""
    try:
        await delete_project(db, project_id=project_id, manager_id=current_manager.id)
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return {"detail": "Project deleted."}


@router.get(
    "/{project_id}/assignments",
    response_model=list[ProjectAssignmentDetailResponse],
)
async def get_project_assignments(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectAssignmentDetailResponse]:
    """List engineer assignments for an owned or assigned project."""
    try:
        assignments = await list_project_assignments(db, project_id, current_user)
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return [ProjectAssignmentDetailResponse.model_validate(item) for item in assignments]


@router.post(
    "/{project_id}/assignments",
    response_model=ProjectAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_engineer(
    project_id: int,
    assignment_data: ProjectAssignmentCreateRequest,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> ProjectAssignmentResponse:
    """Assign a site engineer to a project owned by the authenticated manager."""
    try:
        assignment = await assign_engineer_to_project(
            db,
            project_id=project_id,
            manager_id=current_manager.id,
            engineer_id=assignment_data.engineer_id,
        )
    except (ProjectNotFoundError, EngineerNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvalidEngineerRoleError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except AssignmentAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return ProjectAssignmentResponse.model_validate(assignment)


@router.delete("/{project_id}/assignments/{engineer_id}")
async def remove_engineer(
    project_id: int,
    engineer_id: int,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Remove an assigned site engineer from an owned project."""
    try:
        await remove_engineer_from_project(
            db,
            project_id=project_id,
            manager_id=current_manager.id,
            engineer_id=engineer_id,
        )
    except (ProjectNotFoundError, AssignmentNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return {"detail": "Engineer removed from project."}


@router.patch("/{project_id}/location", response_model=ProjectResponse)
async def configure_project_location(
    project_id: int,
    location_data: ProjectLocationUpdateRequest,
    current_manager: User = Depends(require_project_manager),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Update site GPS coordinates and geofence radius for an owned project."""
    try:
        project = await update_project_location(
            db,
            project_id=project_id,
            manager_id=current_manager.id,
            location_data=location_data,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    return ProjectResponse.model_validate(project)
