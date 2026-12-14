from datetime import datetime
import math
from pathlib import Path
import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.activity import Activity
from app.models.evidence import Evidence
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import _get_project_or_404, _verify_project_read_access

ALLOWED_PHOTO_TYPES = {
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".png": {"image/png"},
    ".webp": {"image/webp"},
}

ALLOWED_VIDEO_TYPES = {
    ".mp4": {"video/mp4"},
    ".mov": {"video/quicktime"},
    ".webm": {"video/webm"},
}

CANONICAL_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}

CHUNK_SIZE = 64 * 1024  # 64 KB


class ActivityNotInProjectError(Exception):
    """Raised when the referenced activity does not belong to the project."""


class EvidenceNotFoundError(Exception):
    """Raised when an evidence record or its stored file cannot be found."""


class InvalidEvidenceFileError(Exception):
    """Raised when the uploaded file type or content is invalid."""


class EvidenceFileTooLargeError(Exception):
    """Raised when the uploaded file exceeds the configured size limit."""


class InvalidCoordinatesError(Exception):
    """Raised when latitude or longitude values are invalid."""


def _validate_coordinates(latitude: float, longitude: float) -> None:
    if not math.isfinite(latitude) or not (-90.0 <= latitude <= 90.0):
        raise InvalidCoordinatesError("Latitude must be between -90 and 90.")
    if not math.isfinite(longitude) or not (-180.0 <= longitude <= 180.0):
        raise InvalidCoordinatesError("Longitude must be between -180 and 180.")


def _validate_media_file(file: UploadFile) -> tuple[str, str, str, int, str]:
    """Validate filename extension and MIME type; return media metadata and size limit."""
    original_filename = Path(file.filename or "").name.strip()
    if not original_filename:
        raise InvalidEvidenceFileError("Uploaded file must have a valid filename.")

    ext = Path(original_filename).suffix.lower()
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()

    if ext in ALLOWED_PHOTO_TYPES and content_type in ALLOWED_PHOTO_TYPES[ext]:
        max_bytes = settings.MAX_PHOTO_SIZE_MB * 1024 * 1024
        return "photo", ext, CANONICAL_MIME_TYPES[ext], max_bytes, original_filename[:255]

    if ext in ALLOWED_VIDEO_TYPES and content_type in ALLOWED_VIDEO_TYPES[ext]:
        max_bytes = settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
        return "video", ext, CANONICAL_MIME_TYPES[ext], max_bytes, original_filename[:255]

    raise InvalidEvidenceFileError(
        "Unsupported file type. Allowed photos: jpg, jpeg, png, webp. Allowed videos: mp4, mov, webm."
    )


async def _save_upload_file(
    file: UploadFile,
    project_id: int,
    extension: str,
    max_bytes: int,
) -> tuple[str, int]:
    """Stream uploaded file to a private local upload folder with a unique UUID filename."""
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    relative_path = Path(f"project_{project_id}") / f"{uuid.uuid4().hex}{extension}"
    target_path = upload_root / relative_path
    target_path.parent.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    try:
        with target_path.open("wb") as buffer:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise EvidenceFileTooLargeError(
                        f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB."
                    )
                buffer.write(chunk)

        if total_bytes == 0:
            raise InvalidEvidenceFileError("Uploaded file cannot be empty.")
    except Exception:
        target_path.unlink(missing_ok=True)
        raise

    return relative_path.as_posix(), total_bytes


def resolve_evidence_file_path(relative_path: str) -> Path:
    """Safely resolve a stored relative path inside UPLOAD_DIR."""
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    full_path = (upload_root / relative_path).resolve()
    if not full_path.is_relative_to(upload_root) or not full_path.is_file():
        raise EvidenceNotFoundError("Evidence file not found on storage.")
    return full_path


async def upload_evidence(
    db: AsyncSession,
    project_id: int,
    activity_id: int,
    user: User,
    file: UploadFile,
    captured_at: datetime,
    latitude: float,
    longitude: float,
) -> Evidence:
    """Validate permissions, activity, coordinates, and file, then save evidence."""
    if user.role != UserRole.SITE_ENGINEER.value:
        raise ProjectPermissionError("Only assigned site engineers can upload evidence.")

    await _get_project_or_404(db, project_id)

    assignment_result = await db.execute(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == project_id,
            ProjectAssignment.engineer_id == user.id,
        )
    )
    if assignment_result.scalar_one_or_none() is None:
        raise ProjectPermissionError("You are not assigned to this project.")

    activity_result = await db.execute(
        select(Activity).where(
            Activity.id == activity_id,
            Activity.project_id == project_id,
        )
    )
    if activity_result.scalar_one_or_none() is None:
        raise ActivityNotInProjectError("Activity not found in this project.")

    _validate_coordinates(latitude, longitude)
    media_type, extension, mime_type, max_bytes, original_filename = _validate_media_file(file)
    relative_path, file_size = await _save_upload_file(file, project_id, extension, max_bytes)

    evidence = Evidence(
        project_id=project_id,
        activity_id=activity_id,
        uploaded_by_id=user.id,
        file_path=relative_path,
        original_filename=original_filename,
        media_type=media_type,
        mime_type=mime_type,
        file_size=file_size,
        captured_at=captured_at,
        latitude=latitude,
        longitude=longitude,
        location_verification_status="pending",
    )
    db.add(evidence)

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        saved_file = (Path(settings.UPLOAD_DIR).resolve() / relative_path).resolve()
        saved_file.unlink(missing_ok=True)
        raise

    await db.refresh(evidence)
    return evidence


async def list_project_evidence(
    db: AsyncSession,
    project_id: int,
    user: User,
    activity_id: int | None = None,
) -> list[Evidence]:
    """List evidence records for an owned or assigned project."""
    await _verify_project_read_access(db, project_id, user)

    query = select(Evidence).where(Evidence.project_id == project_id)
    if activity_id is not None:
        query = query.where(Evidence.activity_id == activity_id)
    query = query.order_by(Evidence.id.asc())

    result = await db.execute(query)
    return list(result.scalars().all())


async def get_evidence_by_id(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
) -> Evidence:
    """Fetch a single evidence record for an owned or assigned project."""
    await _verify_project_read_access(db, project_id, user)

    result = await db.execute(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.project_id == project_id,
        )
    )
    evidence = result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Evidence record not found.")
    return evidence


async def delete_evidence(
    db: AsyncSession,
    project_id: int,
    evidence_id: int,
    user: User,
) -> None:
    """Allow only the uploading site engineer to delete their evidence submission."""
    await _get_project_or_404(db, project_id)

    result = await db.execute(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.project_id == project_id,
        )
    )
    evidence = result.scalar_one_or_none()
    if evidence is None:
        raise EvidenceNotFoundError("Evidence record not found.")

    if user.role != UserRole.SITE_ENGINEER.value or evidence.uploaded_by_id != user.id:
        raise ProjectPermissionError("Only the engineer who uploaded this evidence can delete it.")

    relative_path = evidence.file_path
    await db.delete(evidence)
    await db.commit()

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    stored_file = (upload_root / relative_path).resolve()
    if stored_file.is_relative_to(upload_root):
        stored_file.unlink(missing_ok=True)
