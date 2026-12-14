from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.analysis import AnalysisJobResponse
from app.services.analysis_service import (
    ActiveAnalysisJobExistsError,
    AnalysisJobNotFoundError,
    get_analysis_job,
    list_project_analysis_jobs,
    request_evidence_analysis,
)
from app.services.evidence_service import EvidenceNotFoundError
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Analysis"])


def _handle_analysis_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (ProjectNotFoundError, EvidenceNotFoundError, AnalysisJobNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ActiveAnalysisJobExistsError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/evidence/{evidence_id}/analysis",
    response_model=AnalysisJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_evidence_analysis_job(
    project_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisJobResponse:
    """Request analysis for uploaded evidence inside an assigned project."""
    try:
        job = await request_evidence_analysis(db, project_id, evidence_id, current_user)
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        EvidenceNotFoundError,
        ActiveAnalysisJobExistsError,
    ) as exc:
        raise _handle_analysis_error(exc) from exc

    return AnalysisJobResponse.model_validate(job)


@router.get("/analysis-jobs", response_model=list[AnalysisJobResponse])
async def list_analysis_jobs(
    project_id: int,
    evidence_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnalysisJobResponse]:
    """List analysis jobs for an owned or assigned project."""
    try:
        jobs = await list_project_analysis_jobs(
            db, project_id, current_user, evidence_id=evidence_id
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_analysis_error(exc) from exc

    return [AnalysisJobResponse.model_validate(job) for job in jobs]


@router.get("/analysis-jobs/{job_id}", response_model=AnalysisJobResponse)
async def get_analysis_job_status(
    project_id: int,
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisJobResponse:
    """View status and timestamps of a specific analysis job."""
    try:
        job = await get_analysis_job(db, project_id, job_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, AnalysisJobNotFoundError) as exc:
        raise _handle_analysis_error(exc) from exc

    return AnalysisJobResponse.model_validate(job)
