import asyncio
from datetime import datetime, timezone
from pathlib import Path
import shutil
import uuid

import httpx
from sqlalchemy import delete, func, select

from app.api.routes.delays import (
    get_explanation_embedding_provider,
    get_explanation_llm_provider,
)
from app.api.routes.rag import get_rag_embedding_provider
from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.delay_assessment import DelayAssessment
from app.models.rag_document import RagDocument
from app.models.user import User
from app.services import ai_factory
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    DisabledEmbeddingProvider,
    EmbeddingResponse,
    MockEmbeddingProvider,
    MockLLMProvider,
)
from app.services.analysis_service import process_analysis_job


class Counting768EmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic 768-d embedding provider counting calls for incremental sync tests."""

    name = "counting-768"

    def __init__(self) -> None:
        super().__init__(
            model_name="mock-embedding-768",
            output_dimensionality=settings.EMBEDDING_DIMENSION,
        )
        self.calls: list[str] = []

    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        self.calls.append(text)
        vector = [0.001 for _ in range(settings.EMBEDDING_DIMENSION)]
        lowered = text.lower()
        if "excavation" in lowered or "delay" in lowered:
            vector[0] = 1.0
        if "milestone" in lowered:
            vector[1] = 1.0
        if "evidence" in lowered or "gps" in lowered:
            vector[2] = 1.0
        if max(vector) < 0.5:
            vector[3] = 1.0
        return EmbeddingResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=vector,
            dimensions=len(vector),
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
    password = "StrongPassword123!"
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "role": role,
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return reg.json()["id"], login.json()["access_token"]


async def _get_project_rag_docs(project_id: int) -> list[RagDocument]:
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(RagDocument)
                .where(RagDocument.project_id == project_id)
                .order_by(RagDocument.id.asc())
            )
        ).scalars().all()
        return list(rows)


def test_automatic_rag_sync_across_all_source_mutations_and_pruning(monkeypatch):
    """Verify automatic incremental sync across all 7 source types, isolation, and pruning."""
    suffix = _unique_suffix()
    mgr1_name = f"sync_mgr1_{suffix}"
    mgr2_name = f"sync_mgr2_{suffix}"
    eng1_name = f"sync_eng1_{suffix}"
    created_project_ids: list[int] = []

    async def run():
        provider = Counting768EmbeddingProvider()
        monkeypatch.setattr(ai_factory, "get_embedding_provider", lambda: provider)

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, mgr1_token = await _register_and_login(client, mgr1_name, "project_manager")
                _, mgr2_token = await _register_and_login(client, mgr2_name, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1_name, "site_engineer")

                # 1. Create Project 1 & Project 2 (isolated)
                p1_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "name": f"Sync Tower {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                    },
                )
                assert p1_resp.status_code == 201
                p1_id = p1_resp.json()["id"]
                created_project_ids.append(p1_id)

                p2_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {mgr2_token}"},
                    json={
                        "name": f"Isolated Bridge {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                    },
                )
                assert p2_resp.status_code == 201
                p2_id = p2_resp.json()["id"]
                created_project_ids.append(p2_id)

                assert len(await _get_project_rag_docs(p1_id)) == 1
                assert len(await _get_project_rag_docs(p2_id)) == 1

                # Assign engineer (should not corrupt/touch p2)
                assign_resp = await client.post(
                    f"/api/projects/{p1_id}/assignments",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={"engineer_id": eng1_id},
                )
                assert assign_resp.status_code == 201

                # Update project location -> project doc updated (still 1 doc)
                loc_resp = await client.patch(
                    f"/api/projects/{p1_id}/location",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "site_latitude": 28.6139,
                        "site_longitude": 77.2090,
                        "geofence_radius_meters": 250.0,
                    },
                )
                assert loc_resp.status_code == 200
                p1_docs = await _get_project_rag_docs(p1_id)
                assert len(p1_docs) == 1
                assert "28.613900" in p1_docs[0].content

                # 2. Activity create & update
                act_resp = await client.post(
                    f"/api/projects/{p1_id}/activities",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "name": "Excavation Pit",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-21",
                        "progress": 10.0,
                        "status": "in_progress",
                    },
                )
                assert act_resp.status_code == 201
                a1_id = act_resp.json()["id"]

                act_upd = await client.patch(
                    f"/api/projects/{p1_id}/activities/{a1_id}",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={"progress": 20.0},
                )
                assert act_upd.status_code == 200

                # 3. Milestone create & update
                ms_resp = await client.post(
                    f"/api/projects/{p1_id}/milestones",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "name": "Excavation Inspection Milestone",
                        "planned_date": "2026-03-22",
                        "status": "pending",
                    },
                )
                assert ms_resp.status_code == 201
                m1_id = ms_resp.json()["id"]

                ms_upd = await client.patch(
                    f"/api/projects/{p1_id}/milestones/{m1_id}",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={"status": "at_risk"},
                )
                assert ms_upd.status_code == 200

                # 4. Evidence upload
                ev_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(a1_id),
                        "captured_at": datetime(2026, 3, 15, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6140",
                        "longitude": "77.2091",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("site_pit.jpg", b"\xff\xd8\xff\xe0fake-jpeg-data", "image/jpeg")},
                )
                assert ev_resp.status_code == 201
                ev_id = ev_resp.json()["id"]

                # 5. AnalysisJob request + processing
                job_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence/{ev_id}/analysis",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert job_resp.status_code == 201
                job_id = job_resp.json()["id"]

                async with AsyncSessionLocal() as session:
                    await process_analysis_job(session, job_id)

                # 6. ProgressRecord confirmation (single sync updates activity + creates progress_record)
                prog_resp = await client.post(
                    f"/api/projects/{p1_id}/activities/{a1_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "progress_percentage": 35.0,
                        "evidence_id": ev_id,
                        "notes": "Confirmed after inspection.",
                    },
                )
                assert prog_resp.status_code == 201

                # 7. DelayAssessment evaluation
                da_resp = await client.post(
                    f"/api/projects/{p1_id}/activities/{a1_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={"evaluation_date": "2026-04-01"},
                )
                assert da_resp.status_code == 201

                p1_docs = await _get_project_rag_docs(p1_id)
                assert len(p1_docs) == 7
                assert {d.source_type for d in p1_docs} == {
                    "project",
                    "activity",
                    "milestone",
                    "evidence",
                    "analysis_job",
                    "progress_record",
                    "delay_assessment",
                }
                # Project 2 remained strictly isolated (still just its own 1 project doc)
                p2_docs = await _get_project_rag_docs(p2_id)
                assert len(p2_docs) == 1

                # Manual synchronize on unchanged project generates ZERO new embeddings
                provider.calls.clear()
                sync_resp = await client.post(
                    f"/api/projects/{p1_id}/rag/synchronize",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                )
                assert sync_resp.status_code == 200
                assert sync_resp.json() == {
                    "project_id": p1_id,
                    "total_documents": 7,
                    "created": 0,
                    "updated": 0,
                    "skipped": 7,
                    "deleted": 0,
                }
                assert len(provider.calls) == 0

                # Deleting milestone automatically prunes its obsolete RAG doc
                del_ms = await client.delete(
                    f"/api/projects/{p1_id}/milestones/{m1_id}",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                )
                assert del_ms.status_code == 200
                p1_docs_after_ms_del = await _get_project_rag_docs(p1_id)
                assert len(p1_docs_after_ms_del) == 6
                assert "milestone" not in {d.source_type for d in p1_docs_after_ms_del}

                # Deleting evidence automatically prunes evidence + cascaded analysis_job docs
                del_ev = await client.delete(
                    f"/api/projects/{p1_id}/evidence/{ev_id}",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert del_ev.status_code == 200
                p1_docs_after_ev_del = await _get_project_rag_docs(p1_id)
                assert len(p1_docs_after_ev_del) == 4
                assert {d.source_type for d in p1_docs_after_ev_del} == {
                    "project",
                    "activity",
                    "progress_record",
                    "delay_assessment",
                }
                assert len(await _get_project_rag_docs(p2_id)) == 1
        finally:
            for pid in created_project_ids:
                shutil.rmtree(Path(settings.UPLOAD_DIR) / f"project_{pid}", ignore_errors=True)
            await _cleanup_users(mgr1_name, mgr2_name, eng1_name)
            await engine.dispose()

    asyncio.run(run())


def test_sync_failure_resilience_recovery_and_explanation_after_sync(monkeypatch):
    """Verify business ops succeed when indexing fails, valid docs survive, and manual sync recovers."""
    suffix = _unique_suffix()
    mgr_name = f"res_mgr_{suffix}"

    async def run():
        working_emb = Counting768EmbeddingProvider()
        active_emb: list[BaseEmbeddingProvider] = [working_emb]
        monkeypatch.setattr(ai_factory, "get_embedding_provider", lambda: active_emb[0])

        mock_llm = MockLLMProvider(
            canned_data={
                "summary_explanation": "Excavation is delayed by 11 days after latest schedule review.",
                "contributing_factors": ["Activity progress recorded at 25.0% past 2026-03-21 end date."],
                "missing_information": ["No evidence uploads indexed for this activity."],
                "suggested_actions": ["Review crew capacity and upload current site progress evidence."],
            }
        )
        app.dependency_overrides[get_explanation_llm_provider] = lambda: mock_llm
        app.dependency_overrides[get_explanation_embedding_provider] = lambda: active_emb[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, mgr_token = await _register_and_login(client, mgr_name, "project_manager")

                p_id = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {mgr_token}"},
                        json={
                            "name": f"Resilient Project {suffix}",
                            "planned_start_date": "2026-01-01",
                            "planned_end_date": "2026-12-31",
                        },
                    )
                ).json()["id"]

                a_id = (
                    await client.post(
                        f"/api/projects/{p_id}/activities",
                        headers={"Authorization": f"Bearer {mgr_token}"},
                        json={
                            "name": "Excavation Phase",
                            "planned_start_date": "2026-03-01",
                            "planned_end_date": "2026-03-21",
                            "progress": 25.0,
                        },
                    )
                ).json()["id"]

                m1_id = (
                    await client.post(
                        f"/api/projects/{p_id}/milestones",
                        headers={"Authorization": f"Bearer {mgr_token}"},
                        json={
                            "name": "Initial Milestone",
                            "planned_date": "2026-03-20",
                            "status": "pending",
                        },
                    )
                ).json()["id"]

                initial_docs = await _get_project_rag_docs(p_id)
                assert len(initial_docs) == 3
                initial_project_hash = next(
                    d.content_hash for d in initial_docs if d.source_type == "project"
                )

                # Switch provider to disabled/failing: business operations MUST still succeed
                active_emb[0] = DisabledEmbeddingProvider(reason="Temporary outage.")

                # Add milestone 2, delete milestone 1, and run deterministic delay assessment
                m2_resp = await client.post(
                    f"/api/projects/{p_id}/milestones",
                    headers={"Authorization": f"Bearer {mgr_token}"},
                    json={
                        "name": "Revised Milestone",
                        "planned_date": "2026-04-05",
                        "status": "pending",
                    },
                )
                assert m2_resp.status_code == 201

                del_m1 = await client.delete(
                    f"/api/projects/{p_id}/milestones/{m1_id}",
                    headers={"Authorization": f"Bearer {mgr_token}"},
                )
                assert del_m1.status_code == 200

                da_resp = await client.post(
                    f"/api/projects/{p_id}/activities/{a_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {mgr_token}"},
                    json={"evaluation_date": "2026-04-01"},
                )
                assert da_resp.status_code == 201
                da = da_resp.json()

                # Valid pre-existing docs (including m1) must NOT have been corrupted or pruned while disabled
                docs_while_down = await _get_project_rag_docs(p_id)
                assert len(docs_while_down) == 3
                assert {d.source_type for d in docs_while_down} == {
                    "project",
                    "activity",
                    "milestone",
                }
                assert (
                    next(d.content_hash for d in docs_while_down if d.source_type == "project")
                    == initial_project_hash
                )

                # Restore working provider and recover via manual synchronization endpoint
                active_emb[0] = working_emb
                sync_resp = await client.post(
                    f"/api/projects/{p_id}/rag/synchronize",
                    headers={"Authorization": f"Bearer {mgr_token}"},
                )
                assert sync_resp.status_code == 200
                assert sync_resp.json() == {
                    "project_id": p_id,
                    "total_documents": 4,
                    "created": 2,  # m2 milestone + delay_assessment
                    "updated": 0,
                    "skipped": 2,  # project + activity
                    "deleted": 1,  # m1 milestone pruned
                }

                # Generate grounded explanation after recovery and confirm assessment stayed intact
                exp_resp = await client.post(
                    f"/api/projects/{p_id}/delay-assessments/{da['id']}/explanation",
                    headers={"Authorization": f"Bearer {mgr_token}"},
                )
                assert exp_resp.status_code == 201
                exp_body = exp_resp.json()
                assert exp_body["status"] == "completed"
                assert len(exp_body["retrieved_sources"]) == 4

                async with AsyncSessionLocal() as session:
                    stored_da = await session.get(DelayAssessment, da["id"])
                    assert stored_da.status == da["status"]
                    assert stored_da.variance_days == da["variance_days"]
                    assert stored_da.explanation == da["explanation"]
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(mgr_name)
            await engine.dispose()

    asyncio.run(run())


def test_manual_synchronize_permissions_and_safe_failures(monkeypatch):
    """Verify manager-only permissions and safe failure responses on POST /rag/synchronize."""
    suffix = _unique_suffix()
    mgr1_name = f"perm_mgr1_{suffix}"
    mgr2_name = f"perm_mgr2_{suffix}"
    eng1_name = f"perm_eng1_{suffix}"
    eng2_name = f"perm_eng2_{suffix}"

    async def run():
        current_emb: list[BaseEmbeddingProvider] = [Counting768EmbeddingProvider()]
        monkeypatch.setattr(ai_factory, "get_embedding_provider", lambda: current_emb[0])
        app.dependency_overrides[get_rag_embedding_provider] = lambda: current_emb[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, mgr1_token = await _register_and_login(client, mgr1_name, "project_manager")
                _, mgr2_token = await _register_and_login(client, mgr2_name, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1_name, "site_engineer")
                _, eng2_token = await _register_and_login(client, eng2_name, "site_engineer")

                p_id = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {mgr1_token}"},
                        json={
                            "name": f"Perm Project {suffix}",
                            "planned_start_date": "2026-01-01",
                            "planned_end_date": "2026-12-31",
                        },
                    )
                ).json()["id"]

                await client.post(
                    f"/api/projects/{p_id}/assignments",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={"engineer_id": eng1_id},
                )

                # Non-owning manager and assigned/unassigned engineers are rejected with 403
                for token in (mgr2_token, eng1_token, eng2_token):
                    resp = await client.post(
                        f"/api/projects/{p_id}/rag/synchronize",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    assert resp.status_code == 403

                # Missing project returns 404
                assert (
                    await client.post(
                        "/api/projects/99999999/rag/synchronize",
                        headers={"Authorization": f"Bearer {mgr1_token}"},
                    )
                ).status_code == 404

                # Disabled embedding provider returns 503 with safe message
                current_emb[0] = DisabledEmbeddingProvider(
                    reason="Gemini API key is not configured."
                )
                disabled_resp = await client.post(
                    f"/api/projects/{p_id}/rag/synchronize",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                )
                assert disabled_resp.status_code == 503
                assert "not configured" in disabled_resp.json()["detail"]

                # Provider error containing fake secret returns 502 without leaking secret
                await client.post(
                    f"/api/projects/{p_id}/activities",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                    json={
                        "name": "Unsynced Activity",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-10",
                    },
                )
                leaked_secret = "AIzaSecretTestToken1234567890"
                current_emb[0] = MockEmbeddingProvider(
                    should_fail=True,
                    error_message=f"Provider error with {leaked_secret}",
                )
                fail_resp = await client.post(
                    f"/api/projects/{p_id}/rag/synchronize",
                    headers={"Authorization": f"Bearer {mgr1_token}"},
                )
                assert fail_resp.status_code == 502
                assert leaked_secret not in fail_resp.json()["detail"]
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(mgr1_name, mgr2_name, eng1_name, eng2_name)
            await engine.dispose()

    asyncio.run(run())
