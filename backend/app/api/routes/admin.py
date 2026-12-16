from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_super_admin
from app.db.database import get_db
from app.models.evidence import Evidence
from app.models.user import User
from app.schemas.admin import (
    AdminActivityLogItem,
    AdminAnalysisItem,
    AdminDelayItem,
    AdminEvidenceItem,
    AdminOverviewResponse,
    AdminPaginatedResponse,
    AdminProgressItem,
    AdminProjectDetailResponse,
    AdminProjectItem,
    AdminScheduleItem,
    AdminUserItem,
)
from app.services.admin_service import (
    get_admin_overview,
    get_admin_project_detail,
    list_admin_activity_logs,
    list_admin_analyses,
    list_admin_delays,
    list_admin_evidence,
    list_admin_progress,
    list_admin_projects,
    list_admin_schedules,
    list_admin_users,
)

router = APIRouter(
    prefix="/api/admin",
    tags=["Super Admin"],
    dependencies=[Depends(require_super_admin)],
)


@router.get("/overview", response_model=AdminOverviewResponse)
async def admin_overview(
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminOverviewResponse:
    """Platform-wide statistics and chart datasets (Super Admin only)."""
    return await get_admin_overview(db)


@router.get("/users", response_model=AdminPaginatedResponse[AdminUserItem])
async def admin_users(
    search: str | None = Query(default=None),
    role: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminUserItem]:
    """List all registered users across all roles (Super Admin only)."""
    return await list_admin_users(db, search=search, role=role, page=page, page_size=page_size)


@router.get("/projects", response_model=AdminPaginatedResponse[AdminProjectItem])
async def admin_projects(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminProjectItem]:
    """List all construction projects across all managers (Super Admin only)."""
    return await list_admin_projects(
        db, search=search, status=status_filter, page=page, page_size=page_size
    )


@router.get("/projects/{project_id}", response_model=AdminProjectDetailResponse)
async def admin_project_detail(
    project_id: int,
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminProjectDetailResponse:
    """Retrieve complete project inspection details (Super Admin only)."""
    from app.services.project_service import ProjectNotFoundError

    try:
        return await get_admin_project_detail(db, project_id)
    except ProjectNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/schedules", response_model=AdminPaginatedResponse[AdminScheduleItem])
async def admin_schedules(
    project_id: int | None = Query(default=None, gt=0),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminScheduleItem]:
    """List all uploaded schedule versions platform-wide (Super Admin only)."""
    return await list_admin_schedules(
        db, project_id=project_id, status=status_filter, page=page, page_size=page_size
    )


@router.get("/evidence", response_model=AdminPaginatedResponse[AdminEvidenceItem])
async def admin_evidence(
    project_id: int | None = Query(default=None, gt=0),
    media_type: str | None = Query(default=None),
    location_status: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminEvidenceItem]:
    """List all uploaded photo/video evidence platform-wide (Super Admin only)."""
    return await list_admin_evidence(
        db,
        project_id=project_id,
        media_type=media_type,
        location_status=location_status,
        review_status=review_status,
        page=page,
        page_size=page_size,
    )


@router.get("/evidence/{evidence_id}/download")
async def admin_download_evidence(
    evidence_id: int,
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Serve stored media preview file for any evidence item (Super Admin only)."""
    from app.services.evidence_service import EvidenceNotFoundError, resolve_evidence_file_path

    evidence = (
        await db.execute(select(Evidence).where(Evidence.id == evidence_id))
    ).scalar_one_or_none()
    if evidence is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Evidence record not found."
        )
    try:
        file_path = resolve_evidence_file_path(evidence.file_path)
    except EvidenceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return FileResponse(
        path=file_path,
        media_type=evidence.mime_type,
        filename=evidence.original_filename,
        content_disposition_type="inline",
    )


@router.get("/analyses", response_model=AdminPaginatedResponse[AdminAnalysisItem])
async def admin_analyses(
    project_id: int | None = Query(default=None, gt=0),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminAnalysisItem]:
    """List all AI analysis jobs, results, and approval statuses (Super Admin only)."""
    return await list_admin_analyses(
        db, project_id=project_id, status=status_filter, page=page, page_size=page_size
    )


@router.get("/progress", response_model=AdminPaginatedResponse[AdminProgressItem])
async def admin_progress(
    project_id: int | None = Query(default=None, gt=0),
    source: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminProgressItem]:
    """List all progress records across projects (Super Admin only)."""
    return await list_admin_progress(
        db,
        project_id=project_id,
        source=source,
        approval_status=approval_status,
        page=page,
        page_size=page_size,
    )


@router.get("/delays", response_model=AdminPaginatedResponse[AdminDelayItem])
async def admin_delays(
    project_id: int | None = Query(default=None, gt=0),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminDelayItem]:
    """List all deterministic delay assessments across projects (Super Admin only)."""
    return await list_admin_delays(
        db, project_id=project_id, status=status_filter, page=page, page_size=page_size
    )


@router.get("/activity-logs", response_model=AdminPaginatedResponse[AdminActivityLogItem])
async def admin_activity_logs(
    project_id: int | None = Query(default=None, gt=0),
    action_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminPaginatedResponse[AdminActivityLogItem]:
    """List real audit events from evidence_review_events (Super Admin only)."""
    return await list_admin_activity_logs(
        db,
        project_id=project_id,
        action_type=action_type,
        page=page,
        page_size=page_size,
    )
