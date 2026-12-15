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
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.user import User, UserRole
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.rag_indexing_service import sync_project_rag_safely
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
EARTH_RADIUS_METERS = 6_371_000.0


class ActivityNotInProjectError(Exception):
    """Raised when the referenced activity does not belong to the project."""


class EvidenceNotFoundError(Exception):
    """Raised when an evidence record or its stored file cannot be found."""


class InvalidEvidenceFileError(Exception):
    """Raised when the uploaded file type or content is invalid."""


class EvidenceFileTooLargeError(Exception):
    """Raised when the uploaded file exceeds the configured size limit."""


def calculate_haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate great-circle distance in meters between two GPS coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(EARTH_RADIUS_METERS * c, 2)


def verify_evidence_location(
    project: Project,
    latitude: float | None,
    longitude: float | None,
) -> tuple[float | None, float | None, float | None, str]:
    """Compare submitted GPS coordinates against project geofence settings."""
    stored_lat = latitude if (latitude is not None and math.isfinite(latitude)) else None
    stored_lon = longitude if (longitude is not None and math.isfinite(longitude)) else None

    if stored_lat is None or stored_lon is None:
        return stored_lat, stored_lon, None, "unverified"

    if not (-90.0 <= stored_lat <= 90.0) or not (-180.0 <= stored_lon <= 180.0):
        return stored_lat, stored_lon, None, "unverified"

    if project.site_latitude is None or project.site_longitude is None:
        return stored_lat, stored_lon, None, "unverified"

    distance = calculate_haversine_distance_meters(
        project.site_latitude,
        project.site_longitude,
        stored_lat,
        stored_lon,
    )
    if distance <= project.geofence_radius_meters:
        return stored_lat, stored_lon, distance, "verified"
    return stored_lat, stored_lon, distance, "outside_geofence"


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
    latitude: float | None,
    longitude: float | None,
) -> Evidence:
    """Validate permissions, activity, and file, verify location, and save evidence."""
    if user.role != UserRole.SITE_ENGINEER.value:
        raise ProjectPermissionError("Only assigned site engineers can upload evidence.")

    project = await _get_project_or_404(db, project_id)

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

    media_type, extension, mime_type, max_bytes, original_filename = _validate_media_file(file)
    stored_lat, stored_lon, distance_meters, verification_status = verify_evidence_location(
        project, latitude, longitude
    )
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
        latitude=stored_lat,
        longitude=stored_lon,
        distance_meters=distance_meters,
        location_verification_status=verification_status,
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
    await sync_project_rag_safely(project_id)
    return evidence


async def list_project_evidence(
    db: AsyncSession,
    project_id: int,
    user: User,
    activity_id: int | None = None,
    location_verification_status: str | None = None,
) -> list[Evidence]:
    """List evidence records for an owned or assigned project."""
    await _verify_project_read_access(db, project_id, user)

    query = select(Evidence).where(Evidence.project_id == project_id)
    if activity_id is not None:
        query = query.where(Evidence.activity_id == activity_id)
    if location_verification_status is not None:
        query = query.where(
            Evidence.location_verification_status == location_verification_status
        )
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
    await sync_project_rag_safely(project_id)
