from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.delay import DelayAssessmentResponse, DelayEvaluationRequest, DelayStatus
from app.services.delay_service import (
    DelayAssessmentNotFoundError,
    assess_activity_delay,
    assess_project_delays,
    get_latest_activity_delay_assessment,
    list_project_delay_assessments,
)
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import ActivityNotFoundError

router = APIRouter(prefix="/api/projects/{project_id}", tags=["Delay Detection"])


def _handle_delay_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (ProjectNotFoundError, ActivityNotFoundError, DelayAssessmentNotFoundError),
    ):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/activities/{activity_id}/delay-assessment",
    response_model=DelayAssessmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def evaluate_single_activity_delay(
    project_id: int,
    activity_id: int,
    evaluation_request: DelayEvaluationRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DelayAssessmentResponse:
    """Trigger rule-based delay detection for one activity (owning manager only)."""
    eval_date = evaluation_request.evaluation_date if evaluation_request else None
    try:
        return await assess_activity_delay(
            db, project_id, activity_id, current_user, evaluation_date=eval_date
        )
    except (ProjectNotFoundError, ProjectPermissionError, ActivityNotFoundError) as exc:
        raise _handle_delay_error(exc) from exc


@router.post(
    "/delay-assessments/evaluate",
    response_model=list[DelayAssessmentResponse],
    status_code=status.HTTP_201_CREATED,
)
async def evaluate_all_project_delays(
    project_id: int,
    evaluation_request: DelayEvaluationRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DelayAssessmentResponse]:
    """Trigger rule-based delay detection for all activities in a project."""
    eval_date = evaluation_request.evaluation_date if evaluation_request else None
    try:
        return await assess_project_delays(
            db, project_id, current_user, evaluation_date=eval_date
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_delay_error(exc) from exc


@router.get("/delay-assessments", response_model=list[DelayAssessmentResponse])
async def list_delay_assessments(
    project_id: int,
    activity_id: int | None = Query(default=None),
    status_filter: DelayStatus | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DelayAssessmentResponse]:
    """List delay assessments for an owned or assigned project."""
    try:
        assessments = await list_project_delay_assessments(
            db, project_id, current_user, activity_id=activity_id, status=status_filter
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_delay_error(exc) from exc

    return [DelayAssessmentResponse.model_validate(item) for item in assessments]


@router.get(
    "/activities/{activity_id}/delay-assessments/latest",
    response_model=DelayAssessmentResponse,
)
async def get_latest_delay_assessment(
    project_id: int,
    activity_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DelayAssessmentResponse:
    """View the latest delay assessment for a specific project activity."""
    try:
        assessment = await get_latest_activity_delay_assessment(
            db, project_id, activity_id, current_user
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        DelayAssessmentNotFoundError,
    ) as exc:
        raise _handle_delay_error(exc) from exc

    return DelayAssessmentResponse.model_validate(assessment)
