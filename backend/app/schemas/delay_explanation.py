from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.rag_retrieval_service import DEFAULT_TOP_K, MAX_TOP_K


class DelayExplanationStatus(str, Enum):
    """Allowed generation status values stored on DelayExplanation."""

    COMPLETED = "completed"
    FAILED = "failed"


class LLMDelayExplanationPayload(BaseModel):
    """Validated structured JSON output expected from the LLM provider."""

    summary_explanation: str = Field(..., min_length=1)
    contributing_factors: list[str]
    missing_information: list[str]
    suggested_actions: list[str]

    @field_validator("summary_explanation")
    @classmethod
    def validate_summary_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("summary_explanation cannot be empty.")
        return cleaned

    @field_validator(
        "contributing_factors",
        "missing_information",
        "suggested_actions",
    )
    @classmethod
    def validate_string_list(cls, items: list[str]) -> list[str]:
        cleaned_items: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("All explanation items must be strings.")
            cleaned = item.strip()
            if not cleaned:
                raise ValueError("Explanation list items cannot be blank strings.")
            cleaned_items.append(cleaned)
        return cleaned_items


class RetrievedSourceReference(BaseModel):
    """Traceability metadata for a RAG chunk supplied to the LLM."""

    source_type: str
    source_id: int
    project_id: int
    activity_id: int | None = None
    distance: float
    similarity: float


class DelayExplanationRequest(BaseModel):
    """Optional request parameters for generating a delay assessment explanation."""

    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)
    regenerate: bool = False


class DelayExplanationResponse(BaseModel):
    """Stored RAG-grounded explanation metadata and structured text returned by the API."""

    id: int
    delay_assessment_id: int
    project_id: int
    summary_explanation: str | None
    contributing_factors: list[str]
    missing_information: list[str]
    suggested_actions: list[str]
    retrieved_sources: list[RetrievedSourceReference]
    provider_name: str
    model_name: str
    prompt_version: str
    status: DelayExplanationStatus
    error_message: str | None
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)
