import base64
import json
from typing import Any

import httpx
from pydantic import ValidationError

from app.schemas.vision import (
    VisionAnalysisRequest,
    VisionObservationPayload,
    VisionProviderResponse,
)
from app.services.gemini_provider import GEMINI_API_BASE_URL
from app.services.vision_providers import (
    VISION_RESPONSE_SCHEMA,
    VISION_SYSTEM_PROMPT,
    BaseVisionProvider,
    _extract_request_metadata,
    build_vision_prompt,
)

# Keep inline multimodal payload safely below Gemini's 20 MB request ceiling
MAX_INLINE_PAYLOAD_BYTES = 18 * 1024 * 1024


class GeminiVisionProvider(BaseVisionProvider):
    """Google Gemini async HTTP multimodal client for structured construction inspection."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(model_name=model_name, timeout_seconds=timeout_seconds)
        self._api_key = api_key.strip()
        self._transport = transport

    async def analyze_media(
        self,
        request: VisionAnalysisRequest,
        timeout_seconds: float | None = None,
    ) -> VisionProviderResponse:
        refs, timestamps = _extract_request_metadata(request)

        if not self._api_key:
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Gemini API key is not configured.",
            )

        total_raw_bytes = sum(len(frame.image_bytes) for frame in request.frames)
        # Base64 encoding adds ~33% overhead; guard against oversized inline requests
        if int(total_raw_bytes * 1.35) > MAX_INLINE_PAYLOAD_BYTES:
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Preprocessed media payload exceeds Gemini inline request size limit.",
            )

        parts: list[dict[str, Any]] = [{"text": build_vision_prompt(request)}]
        for frame in request.frames:
            ts_str = (
                f"{frame.timestamp_seconds:.2f}s"
                if frame.timestamp_seconds is not None
                else "N/A"
            )
            parts.append(
                {
                    "text": (
                        f"Frame {frame.frame_ref} "
                        f"(timestamp={ts_str}, evidence_id={frame.evidence_id})"
                    )
                }
            )
            encoded_b64 = base64.b64encode(frame.image_bytes).decode("ascii")
            parts.append(
                {
                    "inlineData": {
                        "mimeType": frame.mime_type,
                        "data": encoded_b64,
                    }
                }
            )

        effective_timeout = timeout_seconds or self.timeout_seconds
        url = f"{GEMINI_API_BASE_URL}/{self.model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": VISION_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": VISION_RESPONSE_SCHEMA,
            },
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
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision analysis request timed out.",
            )
        except httpx.HTTPError:
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision provider request failed.",
            )

        if response.status_code >= 400:
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision provider returned an error response.",
            )

        try:
            body = response.json()
            candidates = body.get("candidates") or []
            candidate_parts = candidates[0]["content"]["parts"]
            raw_text = candidate_parts[0]["text"]
            parsed = json.loads(raw_text)
        except (ValueError, KeyError, IndexError, TypeError):
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision provider returned an invalid structured response.",
            )

        if not isinstance(parsed, dict):
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision response must be a JSON object.",
            )

        try:
            observation = VisionObservationPayload.model_validate(parsed)
        except ValidationError:
            return VisionProviderResponse(
                success=False,
                provider_name=self.name,
                model_name=self.model_name,
                evidence_refs=refs,
                frame_timestamps_seconds=timestamps,
                error_message="Vision provider returned invalid or unsupported observation data.",
            )

        return VisionProviderResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            observation=observation,
            evidence_refs=refs,
            frame_timestamps_seconds=timestamps,
            error_message=None,
        )
