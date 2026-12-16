from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict


class DelayStatus(str, Enum):
    """Allowed rule-based delay assessment statuses."""

    ON_TRACK = "on_track"
    AT_RISK = "at_risk"
    DELAYED = "delayed"
    NOT_YET_DUE = "not_yet_due"


class DelayEvaluationRequest(BaseModel):
    """Optional parameters for triggering a rule-based delay evaluation."""

    evaluation_date: date | None = None


class DelayAssessmentResponse(BaseModel):
    """Delay assessment record returned by delay detection endpoints."""

    id: int
    project_id: int
    activity_id: int
    schedule_version_id: int | None = None
    variance_days: int
    status: DelayStatus
    explanation: str | None
    assessed_at: datetime
    expected_progress: float | None = None
    actual_progress: float | None = None
    progress_gap: float | None = None

    model_config = ConfigDict(from_attributes=True)
