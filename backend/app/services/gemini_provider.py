import json
import math
from typing import Any

import httpx

from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    EmbeddingResponse,
    LLMResponse,
)

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiLLMProvider(BaseLLMProvider):
    """Google Gemini async HTTP client for structured JSON generation."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(model_name=model_name, timeout_seconds=timeout_seconds)
        self._api_key = api_key.strip()
        self._transport = transport

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        if not self._api_key:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Gemini API key is not configured.",
            )

        effective_timeout = timeout_seconds or self.timeout_seconds
        url = f"{GEMINI_API_BASE_URL}/{self.model_name}:generateContent"
        generation_config: dict[str, Any] = {
            "responseMimeType": "application/json",
        }
        if response_schema is not None:
            generation_config["responseSchema"] = response_schema

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            async with httpx.AsyncClient(
                timeout=effective_timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="LLM request timed out.",
            )
        except httpx.HTTPError:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="LLM provider request failed.",
            )

        if response.status_code >= 400:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="LLM provider returned an error response.",
            )

        try:
            body = response.json()
            candidates = body.get("candidates") or []
            parts = candidates[0]["content"]["parts"]
            raw_text = parts[0]["text"]
            parsed = json.loads(raw_text)
        except (ValueError, KeyError, IndexError, TypeError):
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="LLM provider returned an invalid structured response.",
            )

        if not isinstance(parsed, dict):
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="LLM response must be a JSON object.",
            )

        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data=parsed,
            raw_text=raw_text,
        )


class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Google Gemini async HTTP client for text embedding generation."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-embedding-001",
        timeout_seconds: float = 15.0,
        output_dimensionality: int | None = 768,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            output_dimensionality=output_dimensionality,
        )
        self._api_key = api_key.strip()
        self._transport = transport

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
                error_message="Input text cannot be empty.",
            )
        if not self._api_key:
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Gemini API key is not configured.",
            )

        effective_timeout = timeout_seconds or self.timeout_seconds
        url = f"{GEMINI_API_BASE_URL}/{self.model_name}:embedContent"
        payload = {
            "model": f"models/{self.model_name}",
            "content": {"parts": [{"text": text}]},
        }
        if self.output_dimensionality is not None:
            payload["outputDimensionality"] = self.output_dimensionality
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            async with httpx.AsyncClient(
                timeout=effective_timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException:
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Embedding request timed out.",
            )
        except httpx.HTTPError:
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Embedding provider request failed.",
            )

        if response.status_code >= 400:
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Embedding provider returned an error response.",
            )

        try:
            body = response.json()
            raw_values = body["embedding"]["values"]
            if not isinstance(raw_values, list) or not raw_values:
                raise ValueError("Empty embedding vector.")
            vector = [float(val) for val in raw_values]
            if not all(math.isfinite(val) for val in vector):
                raise ValueError("Non-finite embedding value.")
        except (ValueError, KeyError, TypeError):
            return EmbeddingResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Embedding provider returned an invalid vector response.",
            )

        return EmbeddingResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=vector,
            dimensions=len(vector),
        )
