import logging
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models.evidence import Evidence
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.schemas.project import (
    ProjectCreateRequest,
    ProjectLocationUpdateRequest,
    ProjectUpdateRequest,
)
from app.services.exceptions import ProjectNotFoundError
from app.services.rag_indexing_service import sync_project_rag_safely

logger = logging.getLogger(__name__)


class ProjectPermissionError(Exception):
    """Raised when a manager attempts to modify a project they do not own."""


class ProjectValidationError(Exception):
    """Raised when project updates violate cross-field validation rules."""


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


async def _get_readable_project(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> Project:
    """Load a project and verify the user is its owner or an assigned site engineer."""
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if project is None:
        raise ProjectNotFoundError("Project not found.")

    if user.role == UserRole.PROJECT_MANAGER.value:
        if project.created_by_id != user.id:
            raise ProjectPermissionError("You do not have access to this project.")
        return project

    if user.role == UserRole.SITE_ENGINEER.value:
        assigned = (
            await db.execute(
                select(ProjectAssignment.id).where(
                    ProjectAssignment.project_id == project_id,
                    ProjectAssignment.engineer_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if assigned is None:
            raise ProjectPermissionError("You are not assigned to this project.")
        return project

    raise ProjectPermissionError("You do not have access to this project.")


async def get_project_by_id(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> Project:
    """Retrieve a single project for its owning manager or an assigned site engineer."""
    return await _get_readable_project(db, project_id, user)


async def update_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
    project_data: ProjectUpdateRequest,
) -> Project:
    """Partially update editable fields on an owned project and sync RAG safely."""
    project = await _get_owned_project(db, project_id, manager_id)
    updates = project_data.model_dump(exclude_unset=True)

    new_start = updates.get("planned_start_date", project.planned_start_date)
    new_end = updates.get("planned_end_date", project.planned_end_date)
    if new_end < new_start:
        raise ProjectValidationError(
            "planned_end_date cannot be earlier than planned_start_date."
        )

    new_lat = updates.get("site_latitude", project.site_latitude)
    new_lon = updates.get("site_longitude", project.site_longitude)
    if (new_lat is None) != (new_lon is None):
        raise ProjectValidationError(
            "Both site_latitude and site_longitude must be set together or cleared together."
        )

    geofence_changed = any(
        field in updates and updates[field] != getattr(project, field)
        for field in ("site_latitude", "site_longitude", "geofence_radius_meters")
    )

    for field_name, value in updates.items():
        setattr(project, field_name, value)

    if geofence_changed:
        from app.services.evidence_service import reverify_project_evidence_locations

        await reverify_project_evidence_locations(db, project)

    await db.commit()
    await db.refresh(project)
    await sync_project_rag_safely(project.id)
    return project


async def delete_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
) -> None:
    """Delete an owned project; PostgreSQL CASCADE removes dependent records and files are cleaned up."""
    project = await _get_owned_project(db, project_id, manager_id)
    evidence_paths = list(
        (
            await db.execute(
                select(Evidence.file_path).where(Evidence.project_id == project_id)
            )
        )
        .scalars()
        .all()
    )

    await db.delete(project)
    await db.commit()

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    for relative_path in evidence_paths:
        stored_file = (upload_root / relative_path).resolve()
        if stored_file.is_relative_to(upload_root):
            try:
                stored_file.unlink(missing_ok=True)
            except OSError:
                logger.warning("Failed to remove deleted project evidence file cleanly.")


async def list_project_assignments(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> list[ProjectAssignment]:
    """List engineer assignments for an owned project without sensitive user fields."""
    if user.role != UserRole.PROJECT_MANAGER.value:
        raise ProjectPermissionError("Only the owning project manager can view project assignments.")
    await _get_owned_project(db, project_id, user.id)
    result = await db.execute(
        select(ProjectAssignment)
        .options(selectinload(ProjectAssignment.engineer))
        .where(ProjectAssignment.project_id == project_id)
        .order_by(ProjectAssignment.id.asc())
    )
    return list(result.scalars().all())


async def assign_engineer_to_project(
    db: AsyncSession,
    project_id: int,
    manager_id: int,
    engineer_id: int,
) -> ProjectAssignment:
    """Assign a site engineer to an owned project."""
    project = await _get_owned_project(db, project_id, manager_id)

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

    from app.services.notification_service import create_notification

    create_notification(
        db,
        recipient_id=engineer_id,
        actor_id=manager_id,
        project_id=project_id,
        event_type="project_assigned",
        title="Assigned to project",
        message=f"You have been assigned to project '{project.name}'.",
        link_path=f"/app/projects/{project_id}",
    )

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
    """Configure or update site address, GPS coordinates, and geofence radius."""
    project = await _get_owned_project(db, project_id, manager_id)
    if "location" in location_data.model_fields_set:
        project.location = location_data.location
    project.site_latitude = location_data.site_latitude
    project.site_longitude = location_data.site_longitude
    if location_data.geofence_radius_meters is not None:
        project.geofence_radius_meters = location_data.geofence_radius_meters

    from app.services.evidence_service import reverify_project_evidence_locations

    await reverify_project_evidence_locations(db, project)

    await db.commit()
    await db.refresh(project)
    await sync_project_rag_safely(project.id)
    return project


async def list_site_engineers(
    db: AsyncSession,
    search: str | None = None,
) -> list[User]:
    """Return non-sensitive registered site engineer accounts for assignment selection."""
    stmt = (
        select(User)
        .where(User.role == UserRole.SITE_ENGINEER.value)
        .order_by(User.username.asc(), User.id.asc())
    )
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(User.username.ilike(pattern), User.email.ilike(pattern))
        )
    result = await db.execute(stmt)
    return list(result.scalars().all())
