from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AnalysisJobResponse(BaseModel):
    """Status and lifecycle details of an evidence analysis job."""

    id: int
    evidence_id: int
    project_id: int
    activity_id: int
    requested_by_id: int
    status: str
    provider_name: str
    failure_reason: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
