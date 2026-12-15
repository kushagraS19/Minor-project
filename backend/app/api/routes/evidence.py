from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.evidence import EvidenceResponse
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
    if isinstance(exc, InvalidEvidenceFileError):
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
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EvidenceResponse]:
    """List all evidence records for an owned or assigned project."""
    try:
        evidences = await list_project_evidence(
            db,
            project_id,
            current_user,
            activity_id=activity_id,
            location_verification_status=location_verification_status,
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
