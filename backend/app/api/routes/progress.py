from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.progress import (
    ManualProgressConfirmRequest,
    ProgressRecordResponse,
    ProgressReviewRequest,
    ProgressReviewResponse,
    ProgressSource,
)
from app.services.evidence_service import EvidenceNotFoundError
from app.services.progress_service import (
    InvalidProgressReviewError,
    ProgressRecordNotFoundError,
    confirm_activity_progress,
    get_latest_activity_progress,
    list_activity_progress_history,
    review_ai_progress_estimate,
)
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import ActivityNotFoundError

router = APIRouter(
    prefix="/api/projects/{project_id}/activities/{activity_id}/progress",
    tags=["Progress"],
)


def _handle_progress_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (
            ProjectNotFoundError,
            ActivityNotFoundError,
            EvidenceNotFoundError,
            ProgressRecordNotFoundError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/confirm",
    response_model=ProgressRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
async def confirm_progress(
    project_id: int,
    activity_id: int,
    confirm_data: ManualProgressConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProgressRecordResponse:
    """Manually confirm activity progress (owning project manager only)."""
    try:
        record = await confirm_activity_progress(
            db, project_id, activity_id, current_user, confirm_data
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        EvidenceNotFoundError,
    ) as exc:
        raise _handle_progress_error(exc) from exc

    return ProgressRecordResponse.model_validate(record)


@router.post("/{record_id}/review", response_model=ProgressReviewResponse)
async def review_progress_estimate(
    project_id: int,
    activity_id: int,
    record_id: int,
    review_data: ProgressReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProgressReviewResponse:
    """Approve, correct, or reject an AI-estimated progress record (owning manager only)."""
    try:
        ai_record, approved_record = await review_ai_progress_estimate(
            db, project_id, activity_id, record_id, current_user, review_data
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        ProgressRecordNotFoundError,
        InvalidProgressReviewError,
    ) as exc:
        raise _handle_progress_error(exc) from exc

    return ProgressReviewResponse(
        ai_record=ProgressRecordResponse.model_validate(ai_record),
        approved_record=(
            ProgressRecordResponse.model_validate(approved_record)
            if approved_record is not None
            else None
        ),
    )


@router.get("", response_model=list[ProgressRecordResponse])
async def list_progress_history(
    project_id: int,
    activity_id: int,
    source: ProgressSource | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProgressRecordResponse]:
    """List preserved progress history for a project activity."""
    try:
        records = await list_activity_progress_history(
            db, project_id, activity_id, current_user, source=source
        )
    except (ProjectNotFoundError, ProjectPermissionError, ActivityNotFoundError) as exc:
        raise _handle_progress_error(exc) from exc

    return [ProgressRecordResponse.model_validate(item) for item in records]


@router.get("/latest", response_model=ProgressRecordResponse)
async def get_latest_progress(
    project_id: int,
    activity_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProgressRecordResponse:
    """View the latest recorded progress snapshot for a project activity."""
    try:
        record = await get_latest_activity_progress(
            db, project_id, activity_id, current_user
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        ProgressRecordNotFoundError,
    ) as exc:
        raise _handle_progress_error(exc) from exc

    return ProgressRecordResponse.model_validate(record)


@router.post("/{record_id}/review", response_model=ProgressReviewResponse)
async def review_progress_estimate(
    project_id: int,
    activity_id: int,
    record_id: int,
    review_data: ProgressReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProgressReviewResponse:
    """Approve, correct, or reject an AI-estimated progress record (owning manager only)."""
    try:
        ai_record, approved_record = await review_ai_progress_estimate(
            db, project_id, activity_id, record_id, current_user, review_data
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        ProgressRecordNotFoundError,
        InvalidProgressReviewError,
    ) as exc:
        raise _handle_progress_error(exc) from exc

    return ProgressReviewResponse(
        ai_record=ProgressRecordResponse.model_validate(ai_record),
        approved_record=(
            ProgressRecordResponse.model_validate(approved_record)
            if approved_record is not None
            else None
        ),
    )
