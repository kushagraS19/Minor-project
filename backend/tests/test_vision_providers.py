import asyncio
import base64
import hashlib
import json
from pathlib import Path

import cv2
import httpx
import numpy as np
from PIL import Image
import pytest

from app.core.config import Settings
from app.schemas.vision import (
    APPROVED_COMPONENT_NAMES,
    ConstructionComponentType,
    ConstructionStage,
    VisionAnalysisRequest,
    VisionFrameInput,
)
from app.services.ai_factory import get_llm_provider, get_vision_provider
from app.services.gemini_vision_provider import (
    MAX_INLINE_PAYLOAD_BYTES,
    GeminiVisionProvider,
)
from app.services.media_preprocessing_service import preprocess_image, preprocess_video
from app.services.vision_providers import (
    VISION_SYSTEM_PROMPT,
    BaseVisionProvider,
    DisabledVisionProvider,
    MockVisionProvider,
    build_vision_request_from_preprocessed,
)


def _sample_request(timestamps: list[float | None] | None = None) -> VisionAnalysisRequest:
    ts_list = timestamps if timestamps is not None else [None]
    frames = [
        VisionFrameInput(
            frame_ref=f"frame_{idx + 1}",
            mime_type="image/jpeg",
            image_bytes=b"\xff\xd8\xff\xe0fake-jpeg-bytes",
            evidence_id=10,
            timestamp_seconds=ts,
            quality_warnings=[],
        )
        for idx, ts in enumerate(ts_list)
    ]
    return VisionAnalysisRequest(
        project_id=1,
        activity_id=2,
        evidence_id=10,
        construction_type="RCC Residential Building",
        activity_name="First Floor Columns & Beams",
        frames=frames,
    )


def _valid_observation_dict(evidence_refs: list[str] | None = None) -> dict:
    refs = evidence_refs or ["frame_1"]
    return {
        "scene_description": "Reinforced concrete columns and beam formwork visible in active structural bay.",
        "observed_stage": ConstructionStage.SUPERSTRUCTURE.value,
        "components": [
            {
                "component_type": ConstructionComponentType.COLUMNS.value,
                "assessable": True,
                "visual_observation": "Vertical concrete columns poured; formwork stripped on foreground bay.",
                "confidence": 0.88,
                "evidence_refs": [refs[0]],
                "visibility_limitations": [],
            },
            {
                "component_type": ConstructionComponentType.FOUNDATIONS.value,
                "assessable": False,
                "visual_observation": "Foundation area cannot be assessed because ground level is obscured.",
                "confidence": 0.25,
                "evidence_refs": [refs[0]],
                "visibility_limitations": ["Foreground equipment and soil cover block footing view."],
            },
        ],
        "visibility_limitations": ["Far rear columns partially occluded by scaffolding."],
        "missing_visual_evidence": ["No close-up inspection photo of beam stirrup spacing."],
        "overall_confidence": 0.79,
        "cannot_assess_reason": None,
    }


def test_base_contract_prompt_and_secret_safe_repr():
    """Verify BaseVisionProvider cannot be instantiated directly and image bytes stay out of repr."""
    with pytest.raises(TypeError):
        BaseVisionProvider(model_name="abstract")  # type: ignore[abstract]

    req = _sample_request(timestamps=[1.5])
    assert "image_bytes" not in repr(req.frames[0])
    assert "Do NOT estimate, invent, or output numeric completion percentages" in VISION_SYSTEM_PROMPT
    assert set(APPROVED_COMPONENT_NAMES) == {
        "Foundations",
        "Columns",
        "Beams",
        "Slabs",
        "Brickwork",
        "Plastering",
        "Finishing",
    }


def test_vision_factory_independent_from_llm_and_missing_key_fallback():
    """Verify VISION_PROVIDER selection is independent of LLM_PROVIDER and handles missing keys."""
    cfg_independent = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
        LLM_PROVIDER="mock",
        VISION_PROVIDER="gemini",
        VISION_MODEL="gemini-3.5-flash-lite",
        VISION_TIMEOUT_SECONDS=25.0,
        GEMINI_API_KEY="AIzaTestDummyKeyForFactoryCheck",
    )
    assert get_llm_provider(cfg_independent).name == "mock"
    vision = get_vision_provider(cfg_independent)
    assert isinstance(vision, GeminiVisionProvider)
    assert vision.model_name == "gemini-3.5-flash-lite"
    assert vision.timeout_seconds == 25.0

    for blank_key in (None, "   "):
        missing_key_cfg = Settings(
            _env_file=None,
            JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
            VISION_PROVIDER="gemini",
            GEMINI_API_KEY=blank_key,
        )
        disabled = get_vision_provider(missing_key_cfg)
        assert isinstance(disabled, DisabledVisionProvider)

    disabled_cfg = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
        LLM_PROVIDER="gemini",
        VISION_PROVIDER="disabled",
        GEMINI_API_KEY="AIzaTestDummyKeyForFactoryCheck",
    )
    assert isinstance(get_vision_provider(disabled_cfg), DisabledVisionProvider)

    mock_cfg = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
        VISION_PROVIDER="mock",
    )
    assert isinstance(get_vision_provider(mock_cfg), MockVisionProvider)

    bad_cfg = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
        VISION_PROVIDER="unknown_vendor",
    )
    assert isinstance(get_vision_provider(bad_cfg), DisabledVisionProvider)


def test_disabled_and_mock_vision_providers():
    """Verify DisabledVisionProvider and MockVisionProvider behavior and schema enforcement."""

    async def run():
        req = _sample_request(timestamps=[0.0, 2.0])

        disabled = DisabledVisionProvider(reason="Gemini API key is not configured.")
        disabled_res = await disabled.analyze_media(req)
        assert disabled_res.success is False
        assert disabled_res.provider_name == "disabled"
        assert disabled_res.observation is None
        assert disabled_res.evidence_refs == ["frame_1", "frame_2"]
        assert disabled_res.frame_timestamps_seconds == [0.0, 2.0]

        mock_ok = MockVisionProvider()
        ok_res = await mock_ok.analyze_media(req)
        assert ok_res.success is True
        assert ok_res.observation is not None
        assert ok_res.observation.components[0].component_type == ConstructionComponentType.COLUMNS
        assert ok_res.evidence_refs == ["frame_1", "frame_2"]
        assert ok_res.frame_timestamps_seconds == [0.0, 2.0]

        mock_fail = MockVisionProvider(should_fail=True, error_message="Simulated error.")
        fail_res = await mock_fail.analyze_media(req)
        assert fail_res.success is False
        assert fail_res.observation is None

        # Unknown component in mock payload must fail cleanly without fabricating fallback data
        bad_payload = _valid_observation_dict()
        bad_payload["components"][0]["component_type"] = "UnsupportedElevator"
        mock_invalid = MockVisionProvider(canned_data=bad_payload)
        invalid_res = await mock_invalid.analyze_media(req)
        assert invalid_res.success is False
        assert invalid_res.observation is None

    asyncio.run(run())


def test_gemini_vision_valid_request_and_response():
    """Verify Gemini REST multimodal payload format, headers, schema validation, and timestamps."""

    async def run():
        captured: dict = {}
        expected_obs = _valid_observation_dict(["frame_1", "frame_2"])

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": json.dumps(expected_obs)}]}}
                    ]
                },
            )

        provider = GeminiVisionProvider(
            api_key="AIzaTestSecretKeyDoNotLeak",
            model_name="gemini-3.5-flash-lite",
            transport=httpx.MockTransport(handler),
        )
        req = _sample_request(timestamps=[0.0, 2.5])
        res = await provider.analyze_media(req)

        assert res.success is True
        assert res.provider_name == "gemini"
        assert res.model_name == "gemini-3.5-flash-lite"
        assert res.evidence_refs == ["frame_1", "frame_2"]
        assert res.frame_timestamps_seconds == [0.0, 2.5]
        assert res.observation is not None
        assert len(res.observation.components) == 2
        assert res.observation.components[1].assessable is False

        # Verify official Gemini REST endpoint and header-based auth (not query string)
        assert captured["url"] == (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3.5-flash-lite:generateContent"
        )
        assert "key=" not in captured["url"]
        assert captured["headers"]["x-goog-api-key"] == "AIzaTestSecretKeyDoNotLeak"

        # Verify inlineData base64 parts & structured JSON config
        parts = captured["body"]["contents"][0]["parts"]
        inline_parts = [p for p in parts if "inlineData" in p]
        assert len(inline_parts) == 2
        assert inline_parts[0]["inlineData"]["mimeType"] == "image/jpeg"
        assert base64.b64decode(inline_parts[0]["inlineData"]["data"]) == b"\xff\xd8\xff\xe0fake-jpeg-bytes"
        assert captured["body"]["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseSchema" in captured["body"]["generationConfig"]

    asyncio.run(run())


def test_gemini_vision_errors_malformed_json_unknown_components_and_no_secret_leak():
    """Verify safe handling of missing keys, timeouts, HTTP errors, bad JSON, and unknown components."""

    async def run():
        secret_key = "AIzaNeverExposeThisVisionKey12345"
        req = _sample_request()

        # 1. Blank API key fails before making any HTTP call
        no_key_provider = GeminiVisionProvider(api_key="   ")
        no_key_res = await no_key_provider.analyze_media(req)
        assert no_key_res.success is False
        assert "not configured" in (no_key_res.error_message or "")

        # 2. Timeout
        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out", request=request)

        res_timeout = await GeminiVisionProvider(
            api_key=secret_key, transport=httpx.MockTransport(timeout_handler)
        ).analyze_media(req)
        assert res_timeout.success is False
        assert res_timeout.observation is None
        assert res_timeout.error_message == "Vision analysis request timed out."
        assert secret_key not in str(res_timeout)

        # 3. HTTP transport error
        def conn_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        res_conn = await GeminiVisionProvider(
            api_key=secret_key, transport=httpx.MockTransport(conn_handler)
        ).analyze_media(req)
        assert res_conn.success is False
        assert res_conn.error_message == "Vision provider request failed."

        # 4. API 4xx/5xx error
        def http_err_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": f"Bad key {secret_key}"}})

        res_http = await GeminiVisionProvider(
            api_key=secret_key, transport=httpx.MockTransport(http_err_handler)
        ).analyze_media(req)
        assert res_http.success is False
        assert secret_key not in (res_http.error_message or "")

        # 5. Malformed JSON string from model
        def bad_json_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "{bad-json"}]}}]},
            )

        res_bad_json = await GeminiVisionProvider(
            api_key=secret_key, transport=httpx.MockTransport(bad_json_handler)
        ).analyze_media(req)
        assert res_bad_json.success is False
        assert res_bad_json.observation is None

        # 6. Unknown component name in otherwise valid JSON
        unknown_comp_payload = _valid_observation_dict()
        unknown_comp_payload["components"][0]["component_type"] = "SwimmingPool"

        def unknown_comp_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(unknown_comp_payload)}]}}]},
            )

        res_unknown = await GeminiVisionProvider(
            api_key=secret_key, transport=httpx.MockTransport(unknown_comp_handler)
        ).analyze_media(req)
        assert res_unknown.success is False
        assert res_unknown.observation is None

        # 7. Oversized inline payload rejected cleanly without HTTP call
        oversized_req = VisionAnalysisRequest(
            project_id=1,
            construction_type="RCC Building",
            frames=[
                VisionFrameInput(
                    frame_ref="huge",
                    mime_type="image/jpeg",
                    image_bytes=b"x" * MAX_INLINE_PAYLOAD_BYTES,
                )
            ],
        )
        res_oversized = await GeminiVisionProvider(api_key=secret_key).analyze_media(oversized_req)
        assert res_oversized.success is False
        assert "exceeds" in (res_oversized.error_message or "")

    asyncio.run(run())


def test_integration_with_phase_8_2_preprocessed_image_and_video(tmp_path: Path):
    """Verify preprocessed photos and video keyframes integrate cleanly with GeminiVisionProvider."""

    async def run():
        # Create test photo and preserve hash check
        photo_path = tmp_path / "columns_photo.png"
        Image.new("RGB", (320, 240), (60, 120, 180)).save(photo_path, format="PNG")
        photo_sha = hashlib.sha256(photo_path.read_bytes()).hexdigest()

        pre_img = preprocess_image(photo_path, frame_ref="evidence_55_image")
        img_req = build_vision_request_from_preprocessed(
            pre_img,
            project_id=3,
            activity_id=9,
            evidence_id=55,
            construction_type="Commercial Concrete Frame",
            activity_name="Column Casting",
        )
        assert img_req.frames[0].timestamp_seconds is None
        assert img_req.frames[0].evidence_id == 55

        # Create short synthetic 2.0s MP4 with 2 distinct sharp scenes
        video_path = tmp_path / "slab_walkthrough.mp4"
        writer = cv2.VideoWriter(
            str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240)
        )
        assert writer.isOpened()
        try:
            for sec_idx in range(2):
                frame = np.full((240, 320, 3), 230, dtype=np.uint8)
                for y in range(0, 240, 24):
                    for x in range(0, 320, 24):
                        if ((x // 24) + (y // 24)) % 2 == 0:
                            frame[y : y + 24, x : x + 24] = (30, 50, 90)
                cv2.rectangle(
                    frame,
                    (20 + sec_idx * 120, 30),
                    (90 + sec_idx * 120, 200),
                    (0, 180, 255),
                    -1,
                )
                for _ in range(10):
                    writer.write(frame)
        finally:
            writer.release()

        pre_vid = preprocess_video(video_path, frame_interval_seconds=1.0)
        vid_req = build_vision_request_from_preprocessed(
            pre_vid,
            project_id=3,
            activity_id=9,
            evidence_id=56,
            construction_type="Commercial Concrete Frame",
            activity_name="Slab Shuttering",
        )
        assert len(vid_req.frames) == 2
        assert vid_req.frames[0].timestamp_seconds == 0.0
        assert vid_req.frames[1].timestamp_seconds == 1.0

        def vid_handler(request: httpx.Request) -> httpx.Response:
            obs = _valid_observation_dict([f.frame_ref for f in vid_req.frames])
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(obs)}]}}]},
            )

        gemini = GeminiVisionProvider(
            api_key="AIzaMockVideoTestKey",
            transport=httpx.MockTransport(vid_handler),
        )
        res = await gemini.analyze_media(vid_req)
        assert res.success is True
        assert res.frame_timestamps_seconds == [0.0, 1.0]
        assert res.evidence_refs == ["frame_001@t=0.00s", "frame_002@t=1.00s"]
        assert hashlib.sha256(photo_path.read_bytes()).hexdigest() == photo_sha

    asyncio.run(run())
