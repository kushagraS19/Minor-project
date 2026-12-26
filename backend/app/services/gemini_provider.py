import asyncio
import base64
import json
import logging
import math
import re
from typing import Any

import httpx

from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    EmbeddingResponse,
    LLMResponse,
)

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
TRANSIENT_HTTP_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_SAFE_STATUS_TOKEN_RE = re.compile(r"^[A-Z0-9_]{3,40}$")

logger = logging.getLogger(__name__)


def _extract_safe_upstream_status(response: httpx.Response) -> str | None:
    """Extract only an uppercase Google error status code token without exposing raw text or keys."""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                status_token = err.get("status")
                if isinstance(status_token, str) and _SAFE_STATUS_TOKEN_RE.match(status_token):
                    return status_token
    except ValueError:
        pass
    return None


def _compute_retry_delay(
    response: httpx.Response | None,
    attempt: int,
    base_delay: float,
) -> float:
    """Compute bounded retry delay honoring small Retry-After headers when present."""
    if response is not None:
        raw_retry_after = response.headers.get("retry-after")
        if raw_retry_after:
            try:
                parsed = float(raw_retry_after.strip())
                if 0 < parsed <= 5.0:
                    return parsed
            except ValueError:
                pass
    return min(base_delay * (2**attempt), 4.0)


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return cleaned


def _classify_gemini_http_error(provider_label: str, model_name: str, status_code: int) -> str:
    """Map upstream Gemini HTTP status codes to safe, actionable non-secret messages."""
    if status_code in (401, 403):
        return f"{provider_label} authentication failed (HTTP {status_code}). Check GEMINI_API_KEY."
    if status_code == 404:
        return f"Configured Gemini model '{model_name}' was not found or is unavailable (HTTP 404)."
    if status_code == 429:
        return f"{provider_label} quota or rate limit exceeded (HTTP 429). Please retry later."
    if status_code == 400:
        return f"{provider_label} rejected the request format (HTTP 400)."
    if status_code >= 500:
        return f"{provider_label} upstream service is temporarily unavailable (HTTP {status_code})."
    return f"{provider_label} returned an error response (HTTP {status_code})."


class GeminiLLMProvider(BaseLLMProvider):
    """Google Gemini async HTTP client for structured JSON generation."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.6,
    ) -> None:
        super().__init__(model_name=model_name, timeout_seconds=timeout_seconds)
        self._api_key = api_key.strip()
        self._transport = transport
        self._max_retries = max(0, max_retries)
        self._retry_backoff_seconds = max(0.0, retry_backoff_seconds)

    async def _generate_structured_parts(
        self,
        *,
        system_prompt: str,
        user_parts: list[dict[str, Any]],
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
            "contents": [{"role": "user", "parts": user_parts}],
            "generationConfig": generation_config,
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        response: httpx.Response | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=effective_timeout,
                    transport=self._transport,
                ) as client:
                    response = await client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException:
                logger.warning(
                    "Gemini LLM request timed out (model=%s, attempt=%d/%d).",
                    self.model_name,
                    attempt + 1,
                    self._max_retries + 1,
                )
                if attempt < self._max_retries:
                    await asyncio.sleep(
                        _compute_retry_delay(None, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return LLMResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message="LLM request timed out.",
                )
            except httpx.HTTPError as exc:
                logger.warning(
                    "Gemini LLM transport error (model=%s, type=%s, attempt=%d/%d).",
                    self.model_name,
                    type(exc).__name__,
                    attempt + 1,
                    self._max_retries + 1,
                )
                if attempt < self._max_retries:
                    await asyncio.sleep(
                        _compute_retry_delay(None, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return LLMResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message="LLM provider request failed.",
                )

            if response.status_code >= 400:
                upstream_status = _extract_safe_upstream_status(response)
                logger.warning(
                    "Gemini LLM HTTP error (model=%s, status_code=%d, upstream_status=%s, attempt=%d/%d).",
                    self.model_name,
                    response.status_code,
                    upstream_status or "unknown",
                    attempt + 1,
                    self._max_retries + 1,
                )
                if (
                    response.status_code in TRANSIENT_HTTP_STATUS_CODES
                    and attempt < self._max_retries
                ):
                    await asyncio.sleep(
                        _compute_retry_delay(response, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return LLMResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message=_classify_gemini_http_error(
                        "Gemini LLM", self.model_name, response.status_code
                    ),
                )
            break

        assert response is not None

        try:
            body = response.json()
            candidates = body.get("candidates") or []
            parts = candidates[0]["content"]["parts"]
            raw_text = parts[0]["text"]
            parsed = json.loads(_strip_json_fences(raw_text))
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning(
                "Gemini LLM returned unparseable payload (model=%s).",
                self.model_name,
            )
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

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        return await self._generate_structured_parts(
            system_prompt=system_prompt,
            user_parts=[{"text": user_prompt}],
            response_schema=response_schema,
            timeout_seconds=timeout_seconds,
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
                error_message="Document payload cannot be empty.",
            )
        normalized_mime = mime_type.strip() if isinstance(mime_type, str) else ""
        if not normalized_mime:
            return LLMResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                error_message="Document MIME type is required.",
            )
        encoded_b64 = base64.b64encode(document_bytes).decode("ascii")
        user_parts: list[dict[str, Any]] = [
            {"text": user_prompt},
            {
                "inlineData": {
                    "mimeType": normalized_mime,
                    "data": encoded_b64,
                }
            },
        ]
        return await self._generate_structured_parts(
            system_prompt=system_prompt,
            user_parts=user_parts,
            response_schema=response_schema,
            timeout_seconds=timeout_seconds,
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
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.6,
    ) -> None:
        super().__init__(
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            output_dimensionality=output_dimensionality,
        )
        self._api_key = api_key.strip()
        self._transport = transport
        self._max_retries = max(0, max_retries)
        self._retry_backoff_seconds = max(0.0, retry_backoff_seconds)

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

        response: httpx.Response | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=effective_timeout,
                    transport=self._transport,
                ) as client:
                    response = await client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException:
                logger.warning(
                    "Gemini Embedding request timed out (model=%s, attempt=%d/%d).",
                    self.model_name,
                    attempt + 1,
                    self._max_retries + 1,
                )
                if attempt < self._max_retries:
                    await asyncio.sleep(
                        _compute_retry_delay(None, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return EmbeddingResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message="Embedding request timed out.",
                )
            except httpx.HTTPError as exc:
                logger.warning(
                    "Gemini Embedding transport error (model=%s, type=%s, attempt=%d/%d).",
                    self.model_name,
                    type(exc).__name__,
                    attempt + 1,
                    self._max_retries + 1,
                )
                if attempt < self._max_retries:
                    await asyncio.sleep(
                        _compute_retry_delay(None, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return EmbeddingResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message="Embedding provider request failed.",
                )

            if response.status_code >= 400:
                upstream_status = _extract_safe_upstream_status(response)
                logger.warning(
                    "Gemini Embedding HTTP error (model=%s, status_code=%d, upstream_status=%s, attempt=%d/%d).",
                    self.model_name,
                    response.status_code,
                    upstream_status or "unknown",
                    attempt + 1,
                    self._max_retries + 1,
                )
                if (
                    response.status_code in TRANSIENT_HTTP_STATUS_CODES
                    and attempt < self._max_retries
                ):
                    await asyncio.sleep(
                        _compute_retry_delay(response, attempt, self._retry_backoff_seconds)
                    )
                    continue
                return EmbeddingResponse(
                    success=False,
                    provider_name=self.name,
                    model_name=self.model_name,
                    error_message=_classify_gemini_http_error(
                        "Gemini Embedding", self.model_name, response.status_code
                    ),
                )
            break

        assert response is not None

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
