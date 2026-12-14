from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ProgressSource(str, Enum):
    """Distinguishes AI progress estimates from manual manager confirmations."""

    AI_ESTIMATE = "ai_estimate"
    MANUAL_CONFIRMATION = "manual_confirmation"


class ManualProgressConfirmRequest(BaseModel):
    """Request body for a project manager to manually confirm activity progress."""

    progress_percentage: float = Field(..., ge=0.0, le=100.0, allow_inf_nan=False)
    remaining_work_estimate: str | None = Field(default=None, max_length=500)
    evidence_id: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=1000)


class ProgressRecordResponse(BaseModel):
    """Recorded progress snapshot for a construction activity."""

    id: int
    project_id: int
    activity_id: int
    evidence_id: int | None
    analysis_job_id: int | None
    recorded_by_id: int | None
    source: ProgressSource
    progress_percentage: float
    remaining_work_estimate: str | None
    confidence_score: float | None
    notes: str | None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)
