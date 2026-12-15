from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.delay_explanation import RetrievedSourceReference
from app.services.rag_retrieval_service import MAX_TOP_K

CHAT_DEFAULT_TOP_K = 8


class ChatSenderRole(str, Enum):
    """Allowed sender roles within a project intelligence conversation."""

    USER = "user"
    ASSISTANT = "assistant"


class LLMCitedSource(BaseModel):
    """Structured citation reference emitted by the LLM."""

    source_type: str = Field(..., min_length=1)
    source_id: int = Field(..., ge=1)


class LLMProjectChatPayload(BaseModel):
    """Validated structured JSON response expected from the LLM for chat turns."""

    answer: str = Field(..., min_length=1)
    cited_sources: list[LLMCitedSource] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)

    @field_validator("answer")
    @classmethod
    def validate_answer_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("answer cannot be empty.")
        return cleaned

    @field_validator("missing_information")
    @classmethod
    def validate_missing_information(cls, items: list[str]) -> list[str]:
        cleaned_items: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("missing_information items must be strings.")
            cleaned = item.strip()
            if cleaned:
                cleaned_items.append(cleaned)
        return cleaned_items


class ProjectChatConversationCreateRequest(BaseModel):
    """Optional parameters for creating a project chat conversation."""

    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class ProjectChatMessageRequest(BaseModel):
    """Request payload to ask a project intelligence question."""

    message: str = Field(..., min_length=1, max_length=2000)
    activity_id: int | None = Field(default=None, ge=1)
    top_k: int = Field(default=CHAT_DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)

    @field_validator("message")
    @classmethod
    def validate_message_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message cannot be empty.")
        return cleaned


class ProjectChatMessageResponse(BaseModel):
    """Persisted project intelligence chat turn."""

    id: int
    conversation_id: int
    project_id: int
    sender_role: ChatSenderRole
    author_user_id: int | None
    content: str
    supporting_records: list[RetrievedSourceReference]
    missing_information: list[str]
    provider_name: str | None
    model_name: str | None
    prompt_version: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectChatConversationResponse(BaseModel):
    """Summary metadata for a project-scoped conversation."""

    id: int
    project_id: int
    created_by_id: int
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectChatConversationDetailResponse(ProjectChatConversationResponse):
    """Conversation metadata with full chronological message history."""

    messages: list[ProjectChatMessageResponse]


class ProjectChatTurnResponse(BaseModel):
    """Combined result of posting a question and receiving a grounded answer."""

    conversation: ProjectChatConversationResponse
    user_message: ProjectChatMessageResponse
    assistant_message: ProjectChatMessageResponse
