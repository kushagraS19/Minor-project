from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EvidenceResponse(BaseModel):
    """Metadata returned for uploaded construction evidence."""

    id: int
    project_id: int
    activity_id: int
    uploaded_by_id: int
    original_filename: str
    media_type: str
    mime_type: str
    file_size: int
    captured_at: datetime
    uploaded_at: datetime
    latitude: float | None
    longitude: float | None
    gps_accuracy_meters: float | None = None
    distance_meters: float | None
    location_verification_status: str
    verified_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
