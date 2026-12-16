from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.evidence import (
    EvidenceReassignActivityRequest,
    EvidenceResponse,
    EvidenceReviewActionResponse,
    EvidenceReviewEventResponse,
    EvidenceReviewHistoryResponse,
    EvidenceReviewRequest,
    EvidenceReviewStatus,
)
from app.services.evidence_review_service import (
    EvidenceReassignmentError,
    get_evidence_review_history,
    reassign_evidence_activity,
    review_evidence,
)
from app.services.evidence_service import (
    ActivityNotInProjectError,
    EvidenceFileTooLargeError,
    EvidenceNotFoundError,
    GeofenceVerificationError,
    InvalidEvidenceFileError,
    delete_evidence,
    get_evidence_by_id,
    list_project_evidence,
    resolve_evidence_file_path,
    upload_evidence,
)
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError

router = APIRouter(prefix="/api/projects/{project_id}/evidence", tags=["Evidence"])


def _handle_evidence_error(exc: Exception) -> HTTPException:
    if isinstance(exc, GeofenceVerificationError):
        return HTTPException(status_code=exc.status_code, detail=exc.to_detail_dict())
    if isinstance(exc, (ProjectNotFoundError, ActivityNotInProjectError, EvidenceNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, EvidenceFileTooLargeError):
        return HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc))
    if isinstance(exc, (InvalidEvidenceFileError, EvidenceReassignmentError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_evidence(
    project_id: int,
    activity_id: int = Form(...),
    captured_at: datetime = Form(...),
    latitude: float | None = Form(default=None),
    longitude: float | None = Form(default=None),
    gps_accuracy_meters: float | None = Form(default=None),
    gps_captured_at: datetime | None = Form(default=None),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvidenceResponse:
    """Upload photo or video evidence for an assigned project activity."""
    try:
        evidence = await upload_evidence(
            db=db,
            project_id=project_id,
            activity_id=activity_id,
            user=current_user,
            file=file,
            captured_at=captured_at,
            latitude=latitude,
            longitude=longitude,
            gps_accuracy_meters=gps_accuracy_meters,
            gps_captured_at=gps_captured_at,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotInProjectError,
        GeofenceVerificationError,
        InvalidEvidenceFileError,
        EvidenceFileTooLargeError,
    ) as exc:
        raise _handle_evidence_error(exc) from exc

    return EvidenceResponse.model_validate(evidence)


@router.get("", response_model=list[EvidenceResponse])
async def list_evidence(
    project_id: int,
    activity_id: int | None = Query(default=None),
    location_verification_status: str | None = Query(default=None),
    review_status: EvidenceReviewStatus | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EvidenceResponse]:
    """List evidence records for an owned or assigned project."""
    try:
        evidences = await list_project_evidence(
            db,
            project_id,
            current_user,
            activity_id=activity_id,
            location_verification_status=location_verification_status,
            review_status=review_status.value if review_status else None,
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_evidence_error(exc) from exc
    return [EvidenceResponse.model_validate(item) for item in evidences]


@router.get("/{evidence_id}", response_model=EvidenceResponse)
async def get_evidence_metadata(
    project_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvidenceResponse:
    """View metadata for a specific evidence submission."""
    try:
        evidence = await get_evidence_by_id(db, project_id, evidence_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, EvidenceNotFoundError) as exc:
        raise _handle_evidence_error(exc) from exc
    return EvidenceResponse.model_validate(evidence)


@router.get("/{evidence_id}/download")
async def download_evidence(
    project_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Download an evidence file through an authenticated endpoint."""
    try:
        evidence = await get_evidence_by_id(db, project_id, evidence_id, current_user)
        file_path = resolve_evidence_file_path(evidence.file_path)
    except (ProjectNotFoundError, ProjectPermissionError, EvidenceNotFoundError) as exc:
        raise _handle_evidence_error(exc) from exc

    return FileResponse(
        path=file_path,
        media_type=evidence.mime_type,
        filename=evidence.original_filename,
    )


@router.delete("/{evidence_id}")
async def delete_evidence_submission(
    project_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Delete an evidence submission (only allowed for the uploading engineer)."""
    try:
        await delete_evidence(db, project_id, evidence_id, current_user)
    except (ProjectNotFoundError, ProjectPermissionError, EvidenceNotFoundError) as exc:
        raise _handle_evidence_error(exc) from exc
    return {"detail": "Evidence deleted."}


@router.post("/{evidence_id}/review", response_model=EvidenceReviewActionResponse)
async def review_project_evidence(
    project_id: int,
    evidence_id: int,
    payload: EvidenceReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvidenceReviewActionResponse:
    """Allow the owning project manager to approve, flag, or request re-upload of evidence."""
    try:
        evidence, event, advisory = await review_evidence(
            db=db,
            project_id=project_id,
            evidence_id=evidence_id,
            user=current_user,
            review_status=payload.review_status,
            review_notes=payload.review_notes,
        )
    except (ProjectNotFoundError, ProjectPermissionError, EvidenceNotFoundError) as exc:
        raise _handle_evidence_error(exc) from exc

    return EvidenceReviewActionResponse(
        evidence=EvidenceResponse.model_validate(evidence),
        event=EvidenceReviewEventResponse.model_validate(event),
        ai_advisory=advisory,
    )


@router.post(
    "/{evidence_id}/reassign-activity",
    response_model=EvidenceReviewActionResponse,
)
async def reassign_project_evidence_activity(
    project_id: int,
    evidence_id: int,
    payload: EvidenceReassignActivityRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvidenceReviewActionResponse:
    """Allow only the owning project manager to reassign evidence to another project activity."""
    try:
        evidence, event, advisory = await reassign_evidence_activity(
            db=db,
            project_id=project_id,
            evidence_id=evidence_id,
            user=current_user,
            target_activity_id=payload.activity_id,
            notes=payload.notes,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        EvidenceNotFoundError,
        ActivityNotInProjectError,
        EvidenceReassignmentError,
    ) as exc:
        raise _handle_evidence_error(exc) from exc

    return EvidenceReviewActionResponse(
        evidence=EvidenceResponse.model_validate(evidence),
        event=EvidenceReviewEventResponse.model_validate(event),
        ai_advisory=advisory,
    )


@router.get("/{evidence_id}/reviews", response_model=EvidenceReviewHistoryResponse)
async def list_evidence_review_history(
    project_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EvidenceReviewHistoryResponse:
    """View review feedback, advisory mismatch info (manager), and audit history for evidence."""
    try:
        evidence, advisory, events = await get_evidence_review_history(
            db=db,
            project_id=project_id,
            evidence_id=evidence_id,
            user=current_user,
        )
    except (ProjectNotFoundError, ProjectPermissionError, EvidenceNotFoundError) as exc:
        raise _handle_evidence_error(exc) from exc

    return EvidenceReviewHistoryResponse(
        evidence=EvidenceResponse.model_validate(evidence),
        ai_advisory=advisory,
        history=[EvidenceReviewEventResponse.model_validate(item) for item in events],
    )
