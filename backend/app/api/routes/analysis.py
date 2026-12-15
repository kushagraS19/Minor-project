from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.analysis import (
    AnalysisJobResponse,
    AnalysisResultResponse,
    ProgressAggregationDiagnosticsResponse,
)
from app.services import ai_factory
from app.services.analysis_service import (
    ActiveAnalysisJobExistsError,
    AnalysisJobNotFoundError,
    AnalysisResultNotFoundError,
    InvalidAnalysisJobStateError,
    MalformedAnalysisResultError,
    ProgressAggregationDiagnosticsNotFoundError,
    execute_vision_analysis_job,
    get_analysis_job,
    get_analysis_result,
    get_analysis_result_progress_aggregation,
    list_project_analysis_jobs,
    list_project_analysis_results,
    request_evidence_analysis,
)
from app.services.evidence_service import EvidenceNotFoundError
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import ActivityNotFoundError
from app.services.vision_providers import BaseVisionProvider

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Analysis"])


def get_analysis_vision_provider() -> BaseVisionProvider:
    """Dependency providing the configured vision provider (overridable in tests)."""
    return ai_factory.get_vision_provider()


def _handle_analysis_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (
            ProjectNotFoundError,
            EvidenceNotFoundError,
            ActivityNotFoundError,
            AnalysisJobNotFoundError,
            AnalysisResultNotFoundError,
            ProgressAggregationDiagnosticsNotFoundError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (ActiveAnalysisJobExistsError, InvalidAnalysisJobStateError)):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, MalformedAnalysisResultError):
        return HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        )
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/evidence/{evidence_id}/analysis",
    response_model=AnalysisJobResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_evidence_analysis_job(
    project_id: int,
    evidence_id: int,
    execute: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    vision_provider: BaseVisionProvider = Depends(get_analysis_vision_provider),
) -> AnalysisJobResponse:
    """Request analysis for uploaded evidence inside an assigned project.

    When execute=true, runs preprocessing, vision inspection, and result persistence
    synchronously within the request.
    """
    try:
        job = await request_evidence_analysis(
            db,
            project_id,
            evidence_id,
            current_user,
            sync_rag=not execute,
        )
        if execute:
            job, _ = await execute_vision_analysis_job(
                db, job.id, vision_provider=vision_provider
            )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        EvidenceNotFoundError,
        ActiveAnalysisJobExistsError,
        InvalidAnalysisJobStateError,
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


@router.get("/analysis-results", response_model=list[AnalysisResultResponse])
async def list_analysis_results(
    project_id: int,
    activity_id: int | None = Query(default=None, gt=0),
    evidence_id: int | None = Query(default=None, gt=0),
    analysis_job_id: int | None = Query(default=None, gt=0),
    limit: int | None = Query(default=None, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnalysisResultResponse]:
    """List persisted analysis results and aggregation diagnostics for a project."""
    try:
        return await list_project_analysis_results(
            db,
            project_id,
            current_user,
            activity_id=activity_id,
            evidence_id=evidence_id,
            analysis_job_id=analysis_job_id,
            limit=limit,
            offset=offset,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        EvidenceNotFoundError,
        AnalysisJobNotFoundError,
        MalformedAnalysisResultError,
    ) as exc:
        raise _handle_analysis_error(exc) from exc


@router.get(
    "/analysis-results/{result_id}",
    response_model=AnalysisResultResponse,
)
async def get_single_analysis_result(
    project_id: int,
    result_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisResultResponse:
    """Retrieve one persisted analysis result with validated diagnostics."""
    try:
        return await get_analysis_result(db, project_id, result_id, current_user)
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        AnalysisResultNotFoundError,
        MalformedAnalysisResultError,
    ) as exc:
        raise _handle_analysis_error(exc) from exc


@router.get(
    "/analysis-results/{result_id}/progress-aggregation",
    response_model=ProgressAggregationDiagnosticsResponse,
)
async def get_analysis_result_aggregation_diagnostics(
    project_id: int,
    result_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProgressAggregationDiagnosticsResponse:
    """Retrieve persisted deterministic progress aggregation diagnostics for an analysis result."""
    try:
        return await get_analysis_result_progress_aggregation(
            db, project_id, result_id, current_user
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        AnalysisResultNotFoundError,
        ProgressAggregationDiagnosticsNotFoundError,
        MalformedAnalysisResultError,
    ) as exc:
        raise _handle_analysis_error(exc) from exc
