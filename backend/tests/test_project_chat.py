import asyncio
from datetime import date
from typing import Any
import uuid

import httpx
from sqlalchemy import delete

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.api.routes.project_chat import (
    get_chat_embedding_provider,
    get_chat_llm_provider,
)
from app.models.rag_document import RagDocument
from app.models.user import User
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    DisabledLLMProvider,
    EmbeddingResponse,
    LLMResponse,
)
from app.services.gemini_provider import GeminiLLMProvider
from app.services.rag_indexing_service import index_project_documents


class SpyChatEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic 768-d embedding provider for project chat tests."""

    name = "spy-chat-embedding"

    def __init__(self) -> None:
        super().__init__(
            model_name="mock-embedding-768",
            output_dimensionality=settings.EMBEDDING_DIMENSION,
        )

    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        vector = [0.001 for _ in range(settings.EMBEDDING_DIMENSION)]
        lowered = text.lower()
        if "excavation" in lowered or "delay" in lowered:
            vector[0] = 1.0
        if "milestone" in lowered or "progress" in lowered:
            vector[1] = 1.0
        if max(vector) < 0.5:
            vector[2] = 1.0
        return EmbeddingResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=vector,
            dimensions=len(vector),
        )


class SpyChatLLMProvider(BaseLLMProvider):
    """Captures prompts and returns grounded or fabricated-citation test payloads."""

    name = "spy-chat-llm"

    def __init__(self, response_factory=None) -> None:
        super().__init__(model_name="mock-gemini-2.5-flash", timeout_seconds=10.0)
        self.calls: list[dict[str, Any]] = []
        self.response_factory = response_factory

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "response_schema": response_schema,
            }
        )
        data = (
            self.response_factory(system_prompt, user_prompt)
            if self.response_factory is not None
            else {
                "answer": "Grounded answer from retrieved project records.",
                "cited_sources": [],
                "missing_information": [],
            }
        )
        return LLMResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            data=data,
        )


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


async def _register_and_login(
    client: httpx.AsyncClient,
    username: str,
    role: str,
) -> tuple[int, str]:
    email = f"{username}@example.com"
    password = "Password123!"
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "role": role,
        },
    )
    assert reg.status_code == 201, reg.text
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    return user_id, login.json()["access_token"]


async def _setup_project(
    client: httpx.AsyncClient,
    token: str,
    name: str,
    activity_name: str,
) -> tuple[int, int]:
    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": name,
            "description": f"{name} construction scope",
            "location": "Site A",
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-06-30",
        },
    )
    assert proj_resp.status_code == 201, proj_resp.text
    project_id = proj_resp.json()["id"]

    act_resp = await client.post(
        f"/api/projects/{project_id}/activities",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": activity_name,
            "description": f"Work package for {activity_name}",
            "planned_start_date": "2026-01-05",
            "planned_end_date": "2026-02-01",
            "progress": 25.0,
            "status": "in_progress",
        },
    )
    assert act_resp.status_code == 201, act_resp.text
    activity_id = act_resp.json()["id"]

    delay_resp = await client.post(
        f"/api/projects/{project_id}/activities/{activity_id}/delay-assessment",
        headers={"Authorization": f"Bearer {token}"},
        json={"evaluation_date": "2026-02-15"},
    )
    assert delay_resp.status_code == 201, delay_resp.text
    return project_id, activity_id


def test_chat_access_control_and_cross_project_isolation() -> None:
    suffix = _unique_suffix()
    pm1_name = f"chat_pm1_{suffix}"
    pm2_name = f"chat_pm2_{suffix}"
    eng_name = f"chat_eng_{suffix}"

    async def scenario() -> None:
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm1_token = await _register_and_login(client, pm1_name, "project_manager")
                _, pm2_token = await _register_and_login(client, pm2_name, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng_name, "site_engineer")

                proj_a, act_a = await _setup_project(client, pm1_token, "Alpha Tower", "Alpha Excavation")
                proj_b, act_b = await _setup_project(client, pm2_token, "Beta Bridge", "Beta Piling")

                # Assign site engineer to Project A
                assign = await client.post(
                    f"/api/projects/{proj_a}/assignments",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"engineer_id": eng_id},
                )
                assert assign.status_code == 201, assign.text

                # Create conversation as owning manager PM1
                conv_resp = await client.post(
                    f"/api/projects/{proj_a}/chat/conversations",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"title": "Schedule Check"},
                )
                assert conv_resp.status_code == 201, conv_resp.text
                conv_id = conv_resp.json()["id"]

                # Site engineer blocked (403) on all chat endpoints even if assigned
                for method, path, body in [
                    ("POST", f"/api/projects/{proj_a}/chat/conversations", {"title": "Eng"}),
                    ("GET", f"/api/projects/{proj_a}/chat/conversations", None),
                    ("GET", f"/api/projects/{proj_a}/chat/conversations/{conv_id}", None),
                    ("POST", f"/api/projects/{proj_a}/chat/conversations/{conv_id}/messages", {"message": "Status?"}),
                ]:
                    resp = await client.request(
                        method,
                        path,
                        headers={"Authorization": f"Bearer {eng_token}"},
                        json=body,
                    )
                    assert resp.status_code == 403, f"{method} {path}: {resp.text}"

                # Non-owning manager PM2 blocked (403) on Project A chat
                other_pm_resp = await client.get(
                    f"/api/projects/{proj_a}/chat/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                )
                assert other_pm_resp.status_code == 403

                # Cross-project conversation lookup under Project B (owned by PM2) returns 404
                cross_conv_resp = await client.get(
                    f"/api/projects/{proj_b}/chat/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                )
                assert cross_conv_resp.status_code == 404

                # Cross-project activity filter rejected (404)
                cross_act_resp = await client.post(
                    f"/api/projects/{proj_a}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"message": "Check Beta Piling", "activity_id": act_b},
                )
                assert cross_act_resp.status_code == 404
        finally:
            await _cleanup_users(pm1_name, pm2_name, eng_name)
            await engine.dispose()

    asyncio.run(scenario())


def test_chat_grounded_rag_citations_history_and_anti_fabrication() -> None:
    suffix = _unique_suffix()
    pm1_name = f"chat_rag_pm1_{suffix}"
    pm2_name = f"chat_rag_pm2_{suffix}"

    async def scenario() -> None:
        spy_embedding = SpyChatEmbeddingProvider()
        app.dependency_overrides[get_chat_embedding_provider] = lambda: spy_embedding

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm1_token = await _register_and_login(client, pm1_name, "project_manager")
                _, pm2_token = await _register_and_login(client, pm2_name, "project_manager")

                proj_a, act_a = await _setup_project(
                    client, pm1_token, "Alpha Commercial", "Alpha Excavation"
                )
                proj_b, act_b = await _setup_project(
                    client, pm2_token, "Secret Beta Vault", "Secret Beta Tunnelling"
                )

                # Index both projects with deterministic spy embeddings
                async with AsyncSessionLocal() as session:
                    await index_project_documents(session, proj_a, embedding_provider=spy_embedding)
                    await index_project_documents(session, proj_b, embedding_provider=spy_embedding)

                spy_llm = SpyChatLLMProvider(
                    response_factory=lambda _sys, _usr: {
                        "answer": "Alpha Excavation is behind schedule based on the indexed activity and delay records.",
                        "cited_sources": [
                            {"source_type": "activity", "source_id": act_a},
                            {"source_type": "evidence", "source_id": 999999},  # Fabricated
                            {"source_type": "activity", "source_id": act_b},    # Cross-project
                        ],
                        "missing_information": ["No site photos uploaded yet."],
                    }
                )
                app.dependency_overrides[get_chat_llm_provider] = lambda: spy_llm

                conv_resp = await client.post(
                    f"/api/projects/{proj_a}/chat/conversations",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert conv_resp.status_code == 201
                conv_id = conv_resp.json()["id"]

                turn1 = await client.post(
                    f"/api/projects/{proj_a}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"message": "What is delaying Alpha Excavation?"},
                )
                assert turn1.status_code == 201, turn1.text
                body1 = turn1.json()
                assert body1["conversation"]["title"] == "What is delaying Alpha Excavation?"
                assert body1["user_message"]["sender_role"] == "user"
                assert body1["assistant_message"]["sender_role"] == "assistant"
                assert body1["assistant_message"]["provider_name"] == "spy-chat-llm"

                # Prompt contains Project A data only, never Project B
                prompt_text = spy_llm.calls[0]["user_prompt"]
                assert "Alpha Excavation" in prompt_text
                assert "Secret Beta Tunnelling" not in prompt_text

                # Fabricated (999999) and cross-project (act_b) citations are stripped
                supporting = body1["assistant_message"]["supporting_records"]
                assert len(supporting) == 1
                assert supporting[0]["source_type"] == "activity"
                assert supporting[0]["source_id"] == act_a
                assert supporting[0]["project_id"] == proj_a

                # Follow-up question verifies conversation history continuity
                turn2 = await client.post(
                    f"/api/projects/{proj_a}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"message": "Are any milestones impacted?"},
                )
                assert turn2.status_code == 201, turn2.text
                assert "What is delaying Alpha Excavation?" in spy_llm.calls[1]["user_prompt"]

                detail = await client.get(
                    f"/api/projects/{proj_a}/chat/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert detail.status_code == 200
                messages = detail.json()["messages"]
                assert [m["sender_role"] for m in messages] == [
                    "user",
                    "assistant",
                    "user",
                    "assistant",
                ]
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm1_name, pm2_name)
            await engine.dispose()

    asyncio.run(scenario())


def test_chat_empty_rag_fallback_and_disabled_provider_handling() -> None:
    suffix = _unique_suffix()
    pm_name = f"chat_empty_pm_{suffix}"

    async def scenario() -> None:
        spy_embedding = SpyChatEmbeddingProvider()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm_token = await _register_and_login(client, pm_name, "project_manager")

                # Create project directly without running RAG sync so index is empty
                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": f"Empty Index Project {suffix}",
                        "planned_start_date": date(2026, 3, 1).isoformat(),
                        "planned_end_date": date(2026, 8, 1).isoformat(),
                    },
                )
                assert proj_resp.status_code == 201
                proj_id = proj_resp.json()["id"]

                conv_resp = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                conv_id = conv_resp.json()["id"]

                # Remove any auto-indexed RAG docs so we deterministically test empty index fallback
                async with AsyncSessionLocal() as session:
                    await session.execute(
                        delete(RagDocument).where(RagDocument.project_id == proj_id)
                    )
                    await session.commit()

                # Ensure empty RAG index returns grounded fallback with zero LLM calls
                spy_llm = SpyChatLLMProvider()
                app.dependency_overrides[get_chat_llm_provider] = lambda: spy_llm
                app.dependency_overrides[get_chat_embedding_provider] = lambda: spy_embedding

                empty_turn = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"message": "What progress has been recorded?"},
                )
                assert empty_turn.status_code == 201, empty_turn.text
                assistant_msg = empty_turn.json()["assistant_message"]
                assert assistant_msg["provider_name"] == "system"
                assert assistant_msg["supporting_records"] == []
                assert assistant_msg["missing_information"]
                assert len(spy_llm.calls) == 0

                # Now index the project and confirm DisabledLLMProvider raises 503 cleanly
                async with AsyncSessionLocal() as session:
                    await index_project_documents(session, proj_id, embedding_provider=spy_embedding)

                app.dependency_overrides[get_chat_llm_provider] = lambda: DisabledLLMProvider(
                    reason="GEMINI_API_KEY missing"
                )
                unavail_resp = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"message": "Summarize project schedule"},
                )
                assert unavail_resp.status_code == 503

                # Gemini 404/429 upstream errors return safe 503 messages without leaking API keys
                fake_key = "AIzaSyTestSecretKeyNeverExpose999"
                app.dependency_overrides[get_chat_llm_provider] = lambda: GeminiLLMProvider(
                    api_key=fake_key,
                    model_name="gemini-2.5-flash",
                    transport=httpx.MockTransport(
                        lambda _req: httpx.Response(
                            404,
                            json={"error": {"message": f"Model missing for {fake_key}"}},
                        )
                    ),
                )
                model_err_resp = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"message": "Summarize project schedule"},
                )
                assert model_err_resp.status_code == 503
                detail_404 = model_err_resp.json()["detail"]
                assert "HTTP 404" in detail_404
                assert fake_key not in detail_404

                app.dependency_overrides[get_chat_llm_provider] = lambda: GeminiLLMProvider(
                    api_key=fake_key,
                    model_name="gemini-3.5-flash-lite",
                    max_retries=0,
                    transport=httpx.MockTransport(
                        lambda _req: httpx.Response(
                            429,
                            json={"error": {"message": f"Quota exceeded {fake_key}"}},
                        )
                    ),
                )
                quota_err_resp = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"message": "Summarize project schedule"},
                )
                assert quota_err_resp.status_code == 503
                detail_429 = quota_err_resp.json()["detail"]
                assert "quota or rate limit exceeded" in detail_429.lower()
                assert fake_key not in detail_429

                # Transient 503/429 followed by 200 succeeds automatically via bounded retry
                attempts = {"count": 0}

                def flaky_handler(_req: httpx.Request) -> httpx.Response:
                    attempts["count"] += 1
                    if attempts["count"] == 1:
                        return httpx.Response(
                            503,
                            json={"error": {"status": "UNAVAILABLE", "message": "Overloaded"}},
                        )
                    return httpx.Response(
                        200,
                        json={
                            "candidates": [
                                {
                                    "content": {
                                        "parts": [
                                            {
                                                "text": '{"answer":"Recovered after transient 503.","cited_sources":[],"missing_information":[]}'
                                            }
                                        ]
                                    }
                                }
                            ]
                        },
                    )

                app.dependency_overrides[get_chat_llm_provider] = lambda: GeminiLLMProvider(
                    api_key=fake_key,
                    model_name="gemini-3.5-flash-lite",
                    max_retries=2,
                    retry_backoff_seconds=0.05,
                    transport=httpx.MockTransport(flaky_handler),
                )
                recovered_resp = await client.post(
                    f"/api/projects/{proj_id}/chat/conversations/{conv_id}/messages",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"message": "Retry transient check"},
                )
                assert recovered_resp.status_code == 201, recovered_resp.text
                assert attempts["count"] == 2
                assert (
                    recovered_resp.json()["assistant_message"]["content"]
                    == "Recovered after transient 503."
                )
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm_name)
            await engine.dispose()

    asyncio.run(scenario())
