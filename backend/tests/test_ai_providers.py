import asyncio
import base64
import json

import httpx

from app.core.config import Settings
from app.services.ai_factory import get_embedding_provider, get_llm_provider
from app.services.ai_providers import (
    BaseLLMProvider,
    DisabledEmbeddingProvider,
    DisabledLLMProvider,
    LLMResponse,
    MockEmbeddingProvider,
    MockLLMProvider,
)
from app.services.gemini_provider import GeminiEmbeddingProvider, GeminiLLMProvider


def test_ai_configuration_loading_and_secret_masking():
    """Verify AI settings load with defaults, overrides, and masked GEMINI_API_KEY."""
    cfg = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
    )
    assert cfg.LLM_PROVIDER == "gemini"
    assert cfg.GEMINI_API_KEY is None
    assert cfg.LLM_MODEL == "gemini-3.5-flash-lite"
    assert cfg.EMBEDDING_MODEL == "gemini-embedding-001"
    assert cfg.LLM_TIMEOUT_SECONDS == 15.0

    custom = Settings(
        _env_file=None,
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="super-secret-gemini-key",
        LLM_MODEL="gemini-2.5-pro",
        EMBEDDING_MODEL="custom-embedding-001",
        LLM_TIMEOUT_SECONDS=8.5,
    )
    assert custom.LLM_MODEL == "gemini-2.5-pro"
    assert custom.EMBEDDING_MODEL == "custom-embedding-001"
    assert custom.LLM_TIMEOUT_SECONDS == 8.5
    assert "super-secret-gemini-key" not in repr(custom)


def test_missing_api_key_falls_back_to_disabled_without_fabricating_output():
    """Verify missing or blank API keys return disabled providers and never fake AI data."""

    async def run():
        for raw_key in (None, "   "):
            cfg = Settings(
                _env_file=None,
                JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
                LLM_PROVIDER="gemini",
                GEMINI_API_KEY=raw_key,
            )
            llm = get_llm_provider(cfg)
            emb = get_embedding_provider(cfg)

            assert isinstance(llm, DisabledLLMProvider)
            assert isinstance(emb, DisabledEmbeddingProvider)

            llm_res = await llm.generate_structured("sys", "user")
            assert llm_res.success is False
            assert llm_res.data is None
            assert llm_res.provider_name == "disabled"
            assert llm_res.error_message is not None

            emb_res = await emb.generate_embedding("concrete pouring progress")
            assert emb_res.success is False
            assert emb_res.embedding is None
            assert emb_res.dimensions == 0
            assert emb_res.provider_name == "disabled"
            assert emb_res.error_message is not None

    asyncio.run(run())


def test_provider_selection_and_mock_providers():
    """Verify factory selects Gemini, Mock, or Disabled providers accurately."""

    async def run():
        gemini_cfg = Settings(
            _env_file=None,
            JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="fake-key-for-factory-test",
        )
        assert isinstance(get_llm_provider(gemini_cfg), GeminiLLMProvider)
        assert isinstance(get_embedding_provider(gemini_cfg), GeminiEmbeddingProvider)

        disabled_cfg = Settings(
            _env_file=None,
            JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
            LLM_PROVIDER="disabled",
            GEMINI_API_KEY="fake-key-for-factory-test",
        )
        assert isinstance(get_llm_provider(disabled_cfg), DisabledLLMProvider)
        assert isinstance(get_embedding_provider(disabled_cfg), DisabledEmbeddingProvider)

        mock_cfg = Settings(
            _env_file=None,
            JWT_SECRET_KEY="test-jwt-secret-key-at-least-32-bytes",
            LLM_PROVIDER="mock",
        )
        mock_llm = get_llm_provider(mock_cfg)
        mock_emb = get_embedding_provider(mock_cfg)
        assert isinstance(mock_llm, MockLLMProvider)
        assert isinstance(mock_emb, MockEmbeddingProvider)

        llm_ok = await mock_llm.generate_structured("sys", "user")
        assert llm_ok.success is True
        assert llm_ok.data == {"message": "mock structured response"}

        emb_ok = await mock_emb.generate_embedding("steel reinforcement")
        assert emb_ok.success is True
        assert emb_ok.embedding == [0.1, 0.2, 0.3, 0.4]
        assert emb_ok.dimensions == 4

        emb_empty = await mock_emb.generate_embedding("   ")
        assert emb_empty.success is False
        assert emb_empty.embedding is None

    asyncio.run(run())


def test_gemini_llm_and_embedding_response_validation():
    """Verify Gemini providers validate structured JSON and embedding vectors via mock HTTP."""

    async def run():
        secret_key = "fake-secret-do-not-leak"

        def llm_handler(request: httpx.Request) -> httpx.Response:
            assert request.headers.get("x-goog-api-key") == secret_key
            assert secret_key not in str(request.url)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "summary": "Activity is 2 days behind schedule.",
                                                "factors": ["Progress is 40% vs 50% expected."],
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(llm_handler),
        )
        llm_res = await llm.generate_structured("system prompt", "user prompt")
        assert llm_res.success is True
        assert llm_res.provider_name == "gemini"
        assert llm_res.model_name == "gemini-3.5-flash-lite"
        assert llm_res.data == {
            "summary": "Activity is 2 days behind schedule.",
            "factors": ["Progress is 40% vs 50% expected."],
        }

        # Non-object JSON should fail validation
        bad_json_llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "[1, 2, 3]"}]}}]},
                )
            ),
        )
        bad_res = await bad_json_llm.generate_structured("sys", "user")
        assert bad_res.success is False
        assert bad_res.data is None

        # Valid embedding response
        def emb_handler(request: httpx.Request) -> httpx.Response:
            assert request.headers.get("x-goog-api-key") == secret_key
            assert secret_key not in str(request.url)
            return httpx.Response(200, json={"embedding": {"values": [0.12, -0.34, 0.56]}})

        emb = GeminiEmbeddingProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(emb_handler),
        )
        emb_res = await emb.generate_embedding("foundation excavation")
        assert emb_res.success is True
        assert emb_res.model_name == "gemini-embedding-001"
        assert emb_res.embedding == [0.12, -0.34, 0.56]
        assert emb_res.dimensions == 3

        # Empty embedding vector should fail validation
        bad_emb = GeminiEmbeddingProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(200, json={"embedding": {"values": []}})
            ),
        )
        bad_emb_res = await bad_emb.generate_embedding("foundation excavation")
        assert bad_emb_res.success is False
        assert bad_emb_res.embedding is None

    asyncio.run(run())


def test_gemini_timeout_and_error_handling_never_leaks_secrets():
    """Verify timeouts, HTTP errors, and network failures are handled safely without leaking keys."""

    async def run():
        secret_key = "secret-api-key-123456"

        def timeout_handler(_request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        def http_error_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401,
                json={"error": {"message": f"Invalid key {secret_key}"}},
            )

        timeout_llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(timeout_handler),
        )
        t_res = await timeout_llm.generate_structured("sys", "user")
        assert t_res.success is False
        assert t_res.error_message == "LLM request timed out."
        assert secret_key not in t_res.error_message

        err_llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(http_error_handler),
        )
        e_res = await err_llm.generate_structured("sys", "user")
        assert e_res.success is False
        assert "authentication failed (HTTP 401)" in e_res.error_message
        assert secret_key not in e_res.error_message

        timeout_emb = GeminiEmbeddingProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(timeout_handler),
        )
        te_res = await timeout_emb.generate_embedding("test text")
        assert te_res.success is False
        assert te_res.error_message == "Embedding request timed out."
        assert secret_key not in te_res.error_message

        err_emb = GeminiEmbeddingProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(http_error_handler),
        )
        ee_res = await err_emb.generate_embedding("test text")
        assert ee_res.success is False
        assert "authentication failed (HTTP 401)" in ee_res.error_message
        assert secret_key not in ee_res.error_message

    asyncio.run(run())


class _TextOnlyLLMProvider(BaseLLMProvider):
    name = "text-only-stub"

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema=None,
        timeout_seconds=None,
    ) -> LLMResponse:
        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data={"ok": True},
        )


def test_generate_structured_with_document_providers_and_validation():
    """Verify BaseLLMProvider default, DisabledLLMProvider, and MockLLMProvider document behavior."""

    async def run():
        text_only = _TextOnlyLLMProvider(model_name="stub-1")
        unsupported = await text_only.generate_structured_with_document(
            "sys", "user", b"%PDF-1.4 test", "application/pdf"
        )
        assert unsupported.success is False
        assert unsupported.data is None
        assert "not supported" in (unsupported.error_message or "")

        disabled = DisabledLLMProvider(reason="AI disabled")
        dis_res = await disabled.generate_structured_with_document(
            "sys", "user", b"%PDF-1.4 test", "application/pdf"
        )
        assert dis_res.success is False
        assert dis_res.provider_name == "disabled"
        assert dis_res.error_message == "AI disabled"

        mock_ok = MockLLMProvider(canned_data={"activities": []})
        ok_res = await mock_ok.generate_structured_with_document(
            "sys", "user", b"%PDF-1.4 test", "application/pdf"
        )
        assert ok_res.success is True
        assert ok_res.data == {"activities": []}

        empty_bytes = await mock_ok.generate_structured_with_document(
            "sys", "user", b"", "application/pdf"
        )
        assert empty_bytes.success is False
        assert "empty" in (empty_bytes.error_message or "").lower()

        missing_mime = await mock_ok.generate_structured_with_document(
            "sys", "user", b"%PDF-1.4 test", "   "
        )
        assert missing_mime.success is False
        assert "mime" in (missing_mime.error_message or "").lower()

    asyncio.run(run())


def test_gemini_document_payload_parsing_and_error_handling():
    """Verify GeminiLLMProvider sends inlineData PDF payload, parses JSON, and handles errors safely."""

    async def run():
        secret_key = "secret-doc-key-987654"
        sample_pdf = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF"
        captured_payloads: list[dict] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            assert request.headers.get("x-goog-api-key") == secret_key
            assert secret_key not in str(request.url)
            body = json.loads(request.content.decode("utf-8"))
            captured_payloads.append(body)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '```json\n{"activities": [{"name": "Footing"}], "milestones": []}\n```'
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

        gemini = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(ok_handler),
        )
        res = await gemini.generate_structured_with_document(
            system_prompt="Extract schedule",
            user_prompt="Inspect attached PDF",
            document_bytes=sample_pdf,
            mime_type="application/pdf",
            response_schema={"type": "object"},
        )
        assert res.success is True
        assert res.provider_name == "gemini"
        assert res.data == {"activities": [{"name": "Footing"}], "milestones": []}
        assert len(captured_payloads) == 1
        sent = captured_payloads[0]
        assert sent["systemInstruction"] == {"parts": [{"text": "Extract schedule"}]}
        assert sent["generationConfig"]["responseMimeType"] == "application/json"
        assert sent["generationConfig"]["responseSchema"] == {"type": "object"}
        parts = sent["contents"][0]["parts"]
        assert parts[0] == {"text": "Inspect attached PDF"}
        assert parts[1] == {
            "inlineData": {
                "mimeType": "application/pdf",
                "data": base64.b64encode(sample_pdf).decode("ascii"),
            }
        }

        # Empty bytes and missing MIME type fail before calling transport
        def fail_if_called(_req: httpx.Request) -> httpx.Response:
            raise AssertionError("Transport should not be called for invalid document input")

        guard_llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(fail_if_called),
        )
        empty_res = await guard_llm.generate_structured_with_document(
            "sys", "user", b"", "application/pdf"
        )
        assert empty_res.success is False
        assert "empty" in (empty_res.error_message or "").lower()

        mime_res = await guard_llm.generate_structured_with_document(
            "sys", "user", sample_pdf, ""
        )
        assert mime_res.success is False
        assert "mime" in (mime_res.error_message or "").lower()

        # Gemini HTTP error safely mapped without leaking API key
        err_llm = GeminiLLMProvider(
            api_key=secret_key,
            retry_backoff_seconds=0.0,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    400,
                    json={"error": {"message": f"Bad request for {secret_key}"}},
                )
            ),
        )
        err_res = await err_llm.generate_structured_with_document(
            "sys", "user", sample_pdf, "application/pdf"
        )
        assert err_res.success is False
        assert "HTTP 400" in (err_res.error_message or "")
        assert secret_key not in (err_res.error_message or "")

        # Malformed JSON from Gemini fails cleanly
        bad_json_llm = GeminiLLMProvider(
            api_key=secret_key,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "not-json"}]}}]},
                )
            ),
        )
        bad_res = await bad_json_llm.generate_structured_with_document(
            "sys", "user", sample_pdf, "application/pdf"
        )
        assert bad_res.success is False
        assert bad_res.data is None

    asyncio.run(run())
