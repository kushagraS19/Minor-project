from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvidenceReviewStatus(str, Enum):
    """Allowed review lifecycle statuses for submitted evidence."""

    PENDING = "pending"
    APPROVED = "approved"
    FLAGGED = "flagged"
    REUPLOAD_REQUESTED = "reupload_requested"


class EvidenceReviewActionType(str, Enum):
    """Audit event actions recorded for evidence review history."""

    REVIEW = "review"
    REASSIGN_ACTIVITY = "reassign_activity"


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
    review_status: str = EvidenceReviewStatus.PENDING.value
    review_notes: str | None = None
    reviewed_by_id: int | None = None
    reviewed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class EvidenceReviewRequest(BaseModel):
    """Manager decision payload to approve, flag, or request re-upload of evidence."""

    review_status: EvidenceReviewStatus
    review_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("review_notes")
    @classmethod
    def normalize_review_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class EvidenceReassignActivityRequest(BaseModel):
    """Manager-only request to reassign evidence to another activity in the same project."""

    activity_id: int = Field(..., ge=1)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class EvidenceAiAdvisory(BaseModel):
    """Advisory-only AI mismatch check relative to the assigned activity."""

    has_analysis: bool
    mismatch_detected: bool
    advisory_note: str
    observed_stage: str | None = None
    detected_components: list[str] = Field(default_factory=list)
    overall_confidence: float | None = None


class EvidenceReviewEventResponse(BaseModel):
    """Audit history entry for an evidence review or activity reassignment."""

    id: int
    evidence_id: int
    project_id: int
    action_type: EvidenceReviewActionType
    previous_review_status: str | None = None
    new_review_status: str | None = None
    previous_activity_id: int | None = None
    new_activity_id: int | None = None
    notes: str | None = None
    ai_advisory: EvidenceAiAdvisory | None = None
    acted_by_id: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EvidenceReviewActionResponse(BaseModel):
    """Response returned after manager review or activity reassignment."""

    evidence: EvidenceResponse
    event: EvidenceReviewEventResponse
    ai_advisory: EvidenceAiAdvisory


class EvidenceReviewHistoryResponse(BaseModel):
    """Full review feedback and audit trail for an evidence submission."""

    evidence: EvidenceResponse
    ai_advisory: EvidenceAiAdvisory | None = None
    history: list[EvidenceReviewEventResponse]
