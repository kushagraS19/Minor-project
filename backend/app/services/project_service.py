from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.schemas.project import ProjectCreateRequest, ProjectLocationUpdateRequest
from app.services.exceptions import ProjectNotFoundError
from app.services.rag_indexing_service import sync_project_rag_safely


class ProjectPermissionError(Exception):
    """Raised when a manager attempts to modify a project they do not own."""


class EngineerNotFoundError(Exception):
    """Raised when the target engineer user does not exist."""


class InvalidEngineerRoleError(Exception):
    """Raised when trying to assign a user who does not have the site_engineer role."""


class AssignmentAlreadyExistsError(Exception):
    """Raised when an engineer is already assigned to the project."""


class AssignmentNotFoundError(Exception):
    """Raised when attempting to remove a non-existent engineer assignment."""


async def create_project(
    db: AsyncSession,
    manager_id: int,
    project_data: ProjectCreateRequest,
) -> Project:
    """Create a new construction project owned by the given project manager."""
    project = Project(
        name=project_data.name,
        description=project_data.description,
        location=project_data.location,
        site_latitude=project_data.site_latitude,
        site_longitude=project_data.site_longitude,
        geofence_radius_meters=project_data.geofence_radius_meters,
        planned_start_date=project_data.planned_start_date,
        planned_end_date=project_data.planned_end_date,
        created_by_id=manager_id,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    await sync_project_rag_safely(project.id)
    return project


async def list_owned_projects(db: AsyncSession, manager_id: int) -> list[Project]:
    """Return all projects owned by the given project manager."""
    result = await db.execute(
        select(Project)
        .where(Project.created_by_id == manager_id)
        .order_by(Project.id.asc())
    )
    return list(result.scalars().all())


async def list_assigned_projects(db: AsyncSession, engineer_id: int) -> list[Project]:
    """Return all projects assigned to the given site engineer."""
    result = await db.execute(
        select(Project)
        .join(ProjectAssignment, ProjectAssignment.project_id == Project.id)
        .where(ProjectAssignment.engineer_id == engineer_id)
        .order_by(Project.id.asc())
    )
    return list(result.scalars().all())


async def _get_owned_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
) -> Project:
    """Load a project and verify that the given manager owns it."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if project is None:
        raise ProjectNotFoundError("Project not found.")
    if project.created_by_id != manager_id:
        raise ProjectPermissionError("You do not own this project.")
    return project


async def assign_engineer_to_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
    engineer_id: int,
) -> ProjectAssignment:
    """Assign a site engineer to an owned project."""
    await _get_owned_project(db, project_id, manager_id)

    user_result = await db.execute(select(User).where(User.id == engineer_id))
    engineer = user_result.scalar_one_or_none()
    if engineer is None:
        raise EngineerNotFoundError("Engineer user not found.")
    if engineer.role != UserRole.SITE_ENGINEER.value:
        raise InvalidEngineerRoleError("Only users with the site_engineer role can be assigned.")

    existing_result = await db.execute(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.engineer_id == engineer_id,
        )
    )
    if existing_result.scalar_one_or_none() is not None:
        raise AssignmentAlreadyExistsError("Engineer is already assigned to this project.")

    assignment = ProjectAssignment(project_id=project_id, engineer_id=engineer_id)
    db.add(assignment)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AssignmentAlreadyExistsError("Engineer is already assigned to this project.") from exc

    await db.refresh(assignment)
    return assignment


async def remove_engineer_from_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
    engineer_id: int,
) -> None:
    """Remove an assigned site engineer from an owned project."""
    await _get_owned_project(db, project_id, manager_id)

    result = await db.execute(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.engineer_id == engineer_id,
        )
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        raise AssignmentNotFoundError("Engineer is not assigned to this project.")

    await db.delete(assignment)
    await db.commit()


async def update_project_location(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
    location_data: ProjectLocationUpdateRequest,
) -> Project:
    """Configure or update site GPS coordinates and geofence radius for an owned project."""
    project = await _get_owned_project(db, project_id, manager_id)
    project.site_latitude = location_data.site_latitude
    project.site_longitude = location_data.site_longitude
    if location_data.geofence_radius_meters is not None:
        project.geofence_radius_meters = location_data.geofence_radius_meters

    await db.commit()
    await db.refresh(project)
    await sync_project_rag_safely(project.id)
    return project
