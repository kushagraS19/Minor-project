from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel


class LLMResponse(BaseModel):
    """Predictable structured response returned by any LLM provider."""

    success: bool
    provider_name: str
    model_name: str
    data: dict[str, Any] | None = None
    raw_text: str | None = None
    error_message: str | None = None


class EmbeddingResponse(BaseModel):
    """Predictable vector response returned by any embedding provider."""

    success: bool
    provider_name: str
    model_name: str
    embedding: list[float] | None = None
    dimensions: int = 0
    error_message: str | None = None


class BaseLLMProvider(ABC):
    """Provider-independent interface for generating structured LLM responses."""

    name: str = "base"

    def __init__(self, model_name: str, timeout_seconds: float = 15.0) -> None:
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    @abstractmethod
    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Generate a structured JSON response from system and user prompts."""

    async def generate_structured_with_document(
        self,
        system_prompt: str,
        user_prompt: str,
        document_bytes: bytes,
        mime_type: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        """Generate structured JSON from prompts and an attached document payload."""
        return LLMResponse(
            success=False,
            provider_name=self.name,
            model_name=self.model_name,
            data=None,
            error_message=(
                f"Document-based structured generation is not supported by provider '{self.name}'."
            ),
        )


class BaseEmbeddingProvider(ABC):
    """Provider-independent interface for generating text embeddings."""

    name: str = "base"

    def __init__(
        self,
        model_name: str,
        timeout_seconds: float = 15.0,
        output_dimensionality: int | None = None,
    ) -> None:
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.output_dimensionality = output_dimensionality

    @abstractmethod
    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        """Generate a numeric embedding vector for the given text."""


class DisabledLLMProvider(BaseLLMProvider):
    """Returned when LLM credentials are missing or the provider is disabled."""

    name = "disabled"

    def __init__(
        self,
        model_name: str = "unconfigured",
        reason: str = "LLM provider is not configured.",
    ) -> None:
        super().__init__(model_name=model_name)
        self.reason = reason

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            success=False,
            provider_name=self.name,
            model_name=self.model_name,
            data=None,
            error_message=self.reason,
        )

    async def generate_structured_with_document(
        self,
        system_prompt: str,
        user_prompt: str,
        document_bytes: bytes,
        mime_type: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            success=False,
            provider_name=self.name,
            model_name=self.model_name,
            data=None,
            error_message=self.reason,
        )


class DisabledEmbeddingProvider(BaseEmbeddingProvider):
    """Returned when embedding credentials are missing or the provider is disabled."""

    name = "disabled"

    def __init__(
        self,
        model_name: str = "unconfigured",
        reason: str = "Embedding provider is not configured.",
    ) -> None:
        super().__init__(model_name=model_name)
        self.reason = reason

    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        return EmbeddingResponse(
            success=False,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=None,
            dimensions=0,
            error_message=self.reason,
        )


class MockLLMProvider(BaseLLMProvider):
    """Deterministic in-memory LLM provider for automated testing."""

    name = "mock"

    def __init__(
        self,
        model_name: str = "mock-llm",
        timeout_seconds: float = 15.0,
        canned_data: dict[str, Any] | None = None,
        should_fail: bool = False,
        error_message: str = "Mock LLM failure.",
    ) -> None:
        super().__init__(model_name=model_name, timeout_seconds=timeout_seconds)
        self.canned_data = canned_data or {"message": "mock structured response"}
        self.should_fail = should_fail
        self.error_message = error_message

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        if self.should_fail:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                data=None,
                error_message=self.error_message,
            )
        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data=dict(self.canned_data),
        )

    async def generate_structured_with_document(
        self,
        system_prompt: str,
        user_prompt: str,
        document_bytes: bytes,
        mime_type: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        if not document_bytes:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                data=None,
                error_message="Document payload cannot be empty.",
            )
        if not isinstance(mime_type, str) or not mime_type.strip():
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                data=None,
                error_message="Document MIME type is required.",
            )
        return await self.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=response_schema,
            timeout_seconds=timeout_seconds,
        )


class MockEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic in-memory embedding provider for automated testing."""

    name = "mock"

    def __init__(
        self,
        model_name: str = "mock-embedding",
        timeout_seconds: float = 15.0,
        canned_vector: list[float] | None = None,
        should_fail: bool = False,
        error_message: str = "Mock embedding failure.",
    ) -> None:
        super().__init__(model_name=model_name, timeout_seconds=timeout_seconds)
        self.canned_vector = canned_vector or [0.1, 0.2, 0.3, 0.4]
        self.should_fail = should_fail
        self.error_message = error_message

    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        if not text.strip():
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                embedding=None,
                dimensions=0,
                error_message="Input text cannot be empty.",
            )
        if self.should_fail:
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                embedding=None,
                dimensions=0,
                error_message=self.error_message,
            )
        vector = list(self.canned_vector)
        return EmbeddingResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=vector,
            dimensions=len(vector),
        )
