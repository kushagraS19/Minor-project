import asyncio
from datetime import datetime, timezone
import io
from pathlib import Path
import uuid

import httpx
from PIL import Image
import pytest
from sqlalchemy import delete, func, select

from app.api.routes.analysis import get_analysis_vision_provider
from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.delay_assessment import DelayAssessment
from app.models.delay_explanation import DelayExplanation
from app.models.evidence import Evidence
from app.models.milestone import Milestone
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.project_assignment import ProjectAssignment
from app.models.rag_document import RagDocument
from app.models.user import User
from app.services import ai_factory
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    DisabledEmbeddingProvider,
    EmbeddingResponse,
)
from app.services.vision_providers import MockVisionProvider


class _Mock768EmbeddingProvider(BaseEmbeddingProvider):
    name = "mock-768"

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
        vector = [0.002 for _ in range(settings.EMBEDDING_DIMENSION)]
        vector[0] = 1.0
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


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (120, 90), (200, 200, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


async def _register_and_login(
    client: httpx.AsyncClient, username: str, role: str
) -> tuple[int, str]:
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "Password123!",
            "role": role,
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/auth/login",
        json={"email": f"{username}@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    return user_id, login.json()["access_token"]


def test_project_detail_update_and_assignment_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify GET/PATCH project details, assignment listing, RAG sync, and strict permissions."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm1 = f"pm_mgr1_{suffix}"
    pm2 = f"pm_mgr2_{suffix}"
    eng1 = f"pm_eng1_{suffix}"
    eng2 = f"pm_eng2_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory, "get_embedding_provider", lambda: _Mock768EmbeddingProvider()
        )
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                pm1_id, pm1_token = await _register_and_login(client, pm1, "project_manager")
                pm2_id, pm2_token = await _register_and_login(client, pm2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1, "site_engineer")
                eng2_id, eng2_token = await _register_and_login(client, eng2, "site_engineer")

                create_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": f"Original Tower {suffix}",
                        "description": "Initial project scope",
                        "location": "Sector 12, Noida",
                        "planned_start_date": "2026-01-10",
                        "planned_end_date": "2026-06-30",
                    },
                )
                assert create_resp.status_code == 201
                p1_id = create_resp.json()["id"]

                p2_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                    json={
                        "name": f"Other Manager Site {suffix}",
                        "planned_start_date": "2026-02-01",
                        "planned_end_date": "2026-07-01",
                    },
                )
                assert p2_resp.status_code == 201
                p2_id = p2_resp.json()["id"]

                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"engineer_id": eng1_id},
                    )
                ).status_code == 201

                # 1. GET /api/projects/{project_id} access and isolation
                pm1_detail = await client.get(
                    f"/api/projects/{p1_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert pm1_detail.status_code == 200
                assert pm1_detail.json()["name"] == f"Original Tower {suffix}"
                assert pm1_detail.json()["created_by_id"] == pm1_id

                eng1_detail = await client.get(
                    f"/api/projects/{p1_id}",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert eng1_detail.status_code == 200
                assert eng1_detail.json()["id"] == p1_id

                # /assigned route continues working cleanly
                assigned_list = await client.get(
                    "/api/projects/assigned",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert assigned_list.status_code == 200
                assert [item["id"] for item in assigned_list.json()] == [p1_id]

                assert (await client.get(f"/api/projects/{p1_id}")).status_code == 401
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        "/api/projects/99999999",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404

                # 2. GET /api/projects/{project_id}/assignments
                pm1_assigns = await client.get(
                    f"/api/projects/{p1_id}/assignments",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert pm1_assigns.status_code == 200
                assign_rows = pm1_assigns.json()
                assert len(assign_rows) == 1
                assert assign_rows[0]["project_id"] == p1_id
                assert assign_rows[0]["engineer_id"] == eng1_id
                assert assign_rows[0]["engineer"] == {
                    "id": eng1_id,
                    "username": eng1,
                    "email": f"{eng1}@example.com",
                    "role": "site_engineer",
                }
                assert "password_hash" not in assign_rows[0]["engineer"]

                eng1_assigns = await client.get(
                    f"/api/projects/{p1_id}/assignments",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert eng1_assigns.status_code == 200
                assert eng1_assigns.json()[0]["engineer_id"] == eng1_id

                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p2_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 403

                # Assigned engineer still cannot mutate assignments
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                        json={"engineer_id": eng2_id},
                    )
                ).status_code == 403

                # 3. PATCH /api/projects/{project_id} partial update + RAG sync
                patch_resp = await client.patch(
                    f"/api/projects/{p1_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": f"Renamed Tower {suffix}",
                        "status": "in_progress",
                        "planned_end_date": "2026-08-15",
                        "site_latitude": 28.6139,
                        "site_longitude": 77.2090,
                        "geofence_radius_meters": 350.0,
                    },
                )
                assert patch_resp.status_code == 200
                patched = patch_resp.json()
                assert patched["name"] == f"Renamed Tower {suffix}"
                assert patched["status"] == "in_progress"
                assert patched["planned_end_date"] == "2026-08-15"
                # Omitted fields preserved
                assert patched["description"] == "Initial project scope"
                assert patched["location"] == "Sector 12, Noida"
                assert patched["planned_start_date"] == "2026-01-10"
                assert patched["created_by_id"] == pm1_id

                async with AsyncSessionLocal() as session:
                    proj_rag = (
                        await session.execute(
                            select(RagDocument).where(
                                RagDocument.project_id == p1_id,
                                RagDocument.source_type == "project",
                                RagDocument.source_id == p1_id,
                            )
                        )
                    ).scalar_one()
                    assert f"Renamed Tower {suffix}" in proj_rag.content
                    assert "in_progress" in proj_rag.content

                # Validation & ownership protections on PATCH
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"created_by_id": pm2_id},
                    )
                ).status_code == 422
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"name": "   "},
                    )
                ).status_code == 422
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"status": None},
                    )
                ).status_code == 422
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"planned_end_date": "2026-01-01"},  # earlier than 2026-01-10
                    )
                ).status_code == 400
                assert (
                    await client.patch(
                        f"/api/projects/{p2_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                        json={"site_latitude": 28.5},  # unpaired without site_longitude
                    )
                ).status_code == 400
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                        json={"name": "Unauthorized Rename"},
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                        json={"name": "Engineer Rename"},
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        "/api/projects/99999999",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"name": "Missing"},
                    )
                ).status_code == 404
        finally:
            await _cleanup_users(pm1, pm2, eng1, eng2)
            await engine.dispose()

    asyncio.run(run())


def test_project_deletion_cascades_and_cleans_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify DELETE /api/projects/{id} permissions, FK cascades across all child models, and file cleanup."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm1 = f"pd_pm1_{suffix}"
    pm2 = f"pd_pm2_{suffix}"
    eng1 = f"pd_eng1_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory,
            "get_embedding_provider",
            lambda: DisabledEmbeddingProvider(reason="RAG disabled for delete test."),
        )
        app.dependency_overrides[get_analysis_vision_provider] = lambda: MockVisionProvider()

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm1_token = await _register_and_login(client, pm1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1, "site_engineer")

                p1_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": f"Delete Target {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                        "site_latitude": 28.6139,
                        "site_longitude": 77.2090,
                        "geofence_radius_meters": 200.0,
                    },
                )
                assert p1_resp.status_code == 201
                p1_id = p1_resp.json()["id"]

                p2_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                    json={
                        "name": f"Surviving Project {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                    },
                )
                assert p2_resp.status_code == 201
                p2_id = p2_resp.json()["id"]

                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"engineer_id": eng1_id},
                    )
                ).status_code == 201

                act_resp = await client.post(
                    f"/api/projects/{p1_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": "Foundation Work",
                        "planned_start_date": "2026-02-01",
                        "planned_end_date": "2026-03-01",
                    },
                )
                assert act_resp.status_code == 201
                act_id = act_resp.json()["id"]

                ms_resp = await client.post(
                    f"/api/projects/{p1_id}/milestones",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"name": "Foundation Complete", "planned_date": "2026-03-01"},
                )
                assert ms_resp.status_code == 201

                ev_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(act_id),
                        "captured_at": datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("site.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev_resp.status_code == 201
                ev_id = ev_resp.json()["id"]

                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{ev_id}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 201

                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/activities/{act_id}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"progress_percentage": 40.0, "notes": "Manual check."},
                    )
                ).status_code == 201

                da_resp = await client.post(
                    f"/api/projects/{p1_id}/activities/{act_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"evaluation_date": "2026-02-15"},
                )
                assert da_resp.status_code == 201
                da_id = da_resp.json()["id"]

                # Add a DelayExplanation and RagDocument directly so every FK child is exercised
                async with AsyncSessionLocal() as session:
                    ev_row = await session.get(Evidence, ev_id)
                    assert ev_row is not None
                    stored_disk_file = (Path(settings.UPLOAD_DIR).resolve() / ev_row.file_path).resolve()
                    assert stored_disk_file.is_file()

                    session.add(
                        DelayExplanation(
                            delay_assessment_id=da_id,
                            project_id=p1_id,
                            summary_explanation="Test explanation",
                            contributing_factors=[],
                            missing_information=[],
                            suggested_actions=[],
                            retrieved_sources=[],
                            provider_name="mock",
                            model_name="mock",
                            prompt_version="v1",
                            status="completed",
                        )
                    )
                    session.add(
                        RagDocument(
                            project_id=p1_id,
                            activity_id=act_id,
                            source_type="project",
                            source_id=p1_id,
                            content="Test project RAG content",
                            content_hash="abc123",
                            embedding=[0.01] * settings.EMBEDDING_DIMENSION,
                        )
                    )
                    await session.commit()

                # Unauthorized delete attempts rejected
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # Owning manager deletes project
                del_resp = await client.delete(
                    f"/api/projects/{p1_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert del_resp.status_code == 200
                assert del_resp.json() == {"detail": "Project deleted."}

                # Deleted project returns 404 everywhere; uploaded file removed from disk; p2 untouched
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404
                assert not stored_disk_file.exists()

                async with AsyncSessionLocal() as session:
                    assert await session.get(Project, p1_id) is None
                    assert await session.get(Project, p2_id) is not None
                    for model in (
                        ProjectAssignment,
                        Activity,
                        Milestone,
                        Evidence,
                        AnalysisJob,
                        AnalysisResult,
                        ProgressRecord,
                        DelayAssessment,
                        DelayExplanation,
                        RagDocument,
                    ):
                        count = (
                            await session.execute(
                                select(func.count())
                                .select_from(model)
                                .where(model.project_id == p1_id)
                            )
                        ).scalar_one()
                        assert count == 0
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm1, pm2, eng1)
            await engine.dispose()

    asyncio.run(run())


def test_list_site_engineers_manager_only_and_searchable():
    """Verify project managers can list/search site engineers while engineers get 403."""
    suffix = _unique_suffix()
    pm = f"pm_englist_{suffix}"
    eng1 = f"eng_alpha_{suffix}"
    eng2 = f"eng_beta_{suffix}"

    async def run():
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                pm_id, pm_token = await _register_and_login(client, pm, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1, "site_engineer")
                eng2_id, _ = await _register_and_login(client, eng2, "site_engineer")

                # Unauthenticated -> 401; site engineer -> 403
                assert (await client.get("/api/projects/engineers")).status_code == 401
                assert (
                    await client.get(
                        "/api/projects/engineers",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403

                # Manager receives only site_engineer accounts without password hashes
                all_resp = await client.get(
                    "/api/projects/engineers",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert all_resp.status_code == 200
                returned_ids = {item["id"] for item in all_resp.json()}
                assert eng1_id in returned_ids
                assert eng2_id in returned_ids
                assert pm_id not in returned_ids
                assert all("password_hash" not in item for item in all_resp.json())

                # Search query narrows results cleanly
                filtered = await client.get(
                    "/api/projects/engineers",
                    params={"search": eng1},
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert filtered.status_code == 200
                assert [item["id"] for item in filtered.json()] == [eng1_id]
        finally:
            await _cleanup_users(pm, eng1, eng2)
            await engine.dispose()

    asyncio.run(run())
