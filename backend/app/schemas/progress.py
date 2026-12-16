from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ProgressSource(str, Enum):
    """Distinguishes AI progress estimates from manual manager confirmations."""

    AI_ESTIMATE = "ai_estimate"
    MANUAL_CONFIRMATION = "manual_confirmation"


class ProgressApprovalStatus(str, Enum):
    """Manager approval state for progress records."""

    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    CORRECTED = "corrected"
    REJECTED = "rejected"


class ManualProgressConfirmRequest(BaseModel):
    """Request body for a project manager to manually confirm activity progress."""

    progress_percentage: float = Field(..., ge=0.0, le=100.0, allow_inf_nan=False)
    remaining_work_estimate: str | None = Field(default=None, max_length=500)
    evidence_id: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=1000)


class ProgressReviewRequest(BaseModel):
    """Request body for a project manager to approve, correct, or reject an AI progress estimate."""

    decision: ProgressApprovalStatus
    progress_percentage: float | None = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False)
    remaining_work_estimate: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)


class ProgressRecordResponse(BaseModel):
    """Recorded progress snapshot for a construction activity."""

    id: int
    project_id: int
    activity_id: int
    evidence_id: int | None
    analysis_job_id: int | None
    schedule_version_id: int | None = None
    recorded_by_id: int | None
    source: ProgressSource
    approval_status: ProgressApprovalStatus = ProgressApprovalStatus.PENDING_APPROVAL
    reviewed_by_id: int | None = None
    reviewed_at: datetime | None = None
    approved_progress_percentage: float | None = None
    progress_percentage: float
    remaining_work_estimate: str | None
    confidence_score: float | None
    notes: str | None
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProgressReviewResponse(BaseModel):
    """Result of manager review of an AI progress estimate."""

    ai_record: ProgressRecordResponse
    approved_record: ProgressRecordResponse | None = None
