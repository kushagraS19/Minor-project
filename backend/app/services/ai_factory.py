from pydantic import SecretStr

from app.core.config import Settings, settings
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    DisabledEmbeddingProvider,
    DisabledLLMProvider,
    MockEmbeddingProvider,
    MockLLMProvider,
)
from app.services.gemini_provider import GeminiEmbeddingProvider, GeminiLLMProvider
from app.services.gemini_vision_provider import GeminiVisionProvider
from app.services.vision_providers import (
    BaseVisionProvider,
    DisabledVisionProvider,
    MockVisionProvider,
)


def _extract_secret(value: SecretStr | str | None) -> str | None:
    """Safely extract non-empty API key string from SecretStr or str."""
    if value is None:
        return None
    raw = value.get_secret_value() if isinstance(value, SecretStr) else str(value)
    cleaned = raw.strip()
    return cleaned if cleaned else None


def get_llm_provider(app_settings: Settings | None = None) -> BaseLLMProvider:
    """Select the configured LLM provider, falling back safely if credentials are missing."""
    cfg = app_settings or settings
    provider_name = cfg.LLM_PROVIDER.strip().lower()

    if provider_name == "mock":
        return MockLLMProvider(
            model_name=cfg.LLM_MODEL,
            timeout_seconds=cfg.LLM_TIMEOUT_SECONDS,
        )

    if provider_name == "disabled":
        return DisabledLLMProvider(
            model_name=cfg.LLM_MODEL,
            reason="LLM provider is disabled by configuration.",
        )

    if provider_name == "gemini":
        api_key = _extract_secret(cfg.GEMINI_API_KEY)
        if not api_key:
            return DisabledLLMProvider(
                model_name=cfg.LLM_MODEL,
                reason="Gemini API key is not configured.",
            )
        return GeminiLLMProvider(
            api_key=api_key,
            model_name=cfg.LLM_MODEL,
            timeout_seconds=cfg.LLM_TIMEOUT_SECONDS,
        )

    return DisabledLLMProvider(
        model_name=cfg.LLM_MODEL,
        reason=f"Unsupported LLM provider: {provider_name}.",
    )


def get_embedding_provider(app_settings: Settings | None = None) -> BaseEmbeddingProvider:
    """Select the configured embedding provider, falling back safely if credentials are missing."""
    cfg = app_settings or settings
    provider_name = cfg.LLM_PROVIDER.strip().lower()

    if provider_name == "mock":
        return MockEmbeddingProvider(
            model_name=cfg.EMBEDDING_MODEL,
            timeout_seconds=cfg.LLM_TIMEOUT_SECONDS,
        )

    if provider_name == "disabled":
        return DisabledEmbeddingProvider(
            model_name=cfg.EMBEDDING_MODEL,
            reason="Embedding provider is disabled by configuration.",
        )

    if provider_name == "gemini":
        api_key = _extract_secret(cfg.GEMINI_API_KEY)
        if not api_key:
            return DisabledEmbeddingProvider(
                model_name=cfg.EMBEDDING_MODEL,
                reason="Gemini API key is not configured.",
            )
        return GeminiEmbeddingProvider(
            api_key=api_key,
            model_name=cfg.EMBEDDING_MODEL,
            timeout_seconds=cfg.LLM_TIMEOUT_SECONDS,
            output_dimensionality=cfg.EMBEDDING_DIMENSION,
        )

    return DisabledEmbeddingProvider(
        model_name=cfg.EMBEDDING_MODEL,
        reason=f"Unsupported embedding provider: {provider_name}.",
    )


def get_vision_provider(app_settings: Settings | None = None) -> BaseVisionProvider:
    """Select the configured vision provider independently from text LLM settings."""
    cfg = app_settings or settings
    provider_name = cfg.VISION_PROVIDER.strip().lower()

    if provider_name == "mock":
        return MockVisionProvider(
            model_name=cfg.VISION_MODEL,
            timeout_seconds=cfg.VISION_TIMEOUT_SECONDS,
        )

    if provider_name == "disabled":
        return DisabledVisionProvider(
            model_name=cfg.VISION_MODEL,
            reason="Vision provider is disabled by configuration.",
        )

    if provider_name == "gemini":
        api_key = _extract_secret(cfg.GEMINI_API_KEY)
        if not api_key:
            return DisabledVisionProvider(
                model_name=cfg.VISION_MODEL,
                reason="Gemini API key is not configured.",
            )
        return GeminiVisionProvider(
            api_key=api_key,
            model_name=cfg.VISION_MODEL,
            timeout_seconds=cfg.VISION_TIMEOUT_SECONDS,
        )

    return DisabledVisionProvider(
        model_name=cfg.VISION_MODEL,
        reason=f"Unsupported vision provider: {provider_name}.",
    )
