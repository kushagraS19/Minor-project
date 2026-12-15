import asyncio
from pathlib import Path
import uuid

import httpx
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.analysis_job import AnalysisJob
from app.models.evidence import Evidence
from app.models.user import User
from app.services.analysis_service import (
    BaseAnalysisProvider,
    PlaceholderAnalysisProvider,
    process_analysis_job,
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
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return user_id, login.json()["access_token"]


async def _setup_evidence(
    client: httpx.AsyncClient,
    pm_token: str,
    eng_id: int,
    eng_token: str,
) -> tuple[int, int, int]:
    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": f"Analysis Site {_unique_suffix()}",
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-12-31",
            "site_latitude": 28.6139,
            "site_longitude": 77.2090,
            "geofence_radius_meters": 200.0,
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    assert (
        await client.post(
            f"/api/projects/{project_id}/assignments",
            headers={"Authorization": f"Bearer {pm_token}"},
            json={"engineer_id": eng_id},
        )
    ).status_code == 201

    act_resp = await client.post(
        f"/api/projects/{project_id}/activities",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": "Brickwork Wall",
            "planned_start_date": "2026-02-01",
            "planned_end_date": "2026-02-20",
        },
    )
    assert act_resp.status_code == 201
    activity_id = act_resp.json()["id"]

    ev_resp = await client.post(
        f"/api/projects/{project_id}/evidence",
        headers={"Authorization": f"Bearer {eng_token}"},
        data={
            "activity_id": str(activity_id),
            "captured_at": "2026-02-05T10:30:00Z",
            "latitude": "28.6139",
            "longitude": "77.2090",
            "gps_accuracy_meters": "10.0",
        },
        files={"file": ("wall.jpg", b"jpeg-data", "image/jpeg")},
    )
    assert ev_resp.status_code == 201
    return project_id, activity_id, ev_resp.json()["id"]


class _CrashingProvider(BaseAnalysisProvider):
    name = "crashing_test"

    async def analyze_evidence(self, evidence: Evidence):
        raise RuntimeError("sensitive internal connection string leaked here")


def test_create_view_and_duplicate_active_analysis_job(tmp_path, monkeypatch):
    """Verify job creation, status viewing, duplicate active job rejection, and DB constraint."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_an_{suffix}"
    eng = f"eng_an_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id, evidence_id = await _setup_evidence(
                    client, pm_token, eng_id, eng_token
                )

                create_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{evidence_id}/analysis",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert create_resp.status_code == 201
                job = create_resp.json()
                job_id = job["id"]
                assert job["evidence_id"] == evidence_id
                assert job["project_id"] == project_id
                assert job["activity_id"] == activity_id
                assert job["requested_by_id"] == eng_id
                assert job["status"] == "pending"
                assert job["provider_name"] == "placeholder"
                assert job["failure_reason"] is None
                assert job["created_at"] is not None
                assert job["started_at"] is None
                assert job["completed_at"] is None

                # Duplicate active job rejected with HTTP 409
                dup_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{evidence_id}/analysis",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert dup_resp.status_code == 409

                # Database-level partial unique index also rejects active duplicates
                async with AsyncSessionLocal() as session:
                    session.add(
                        AnalysisJob(
                            evidence_id=evidence_id,
                            project_id=project_id,
                            activity_id=activity_id,
                            requested_by_id=eng_id,
                            status="processing",
                        )
                    )
                    try:
                        await session.commit()
                        raise AssertionError("Expected IntegrityError for duplicate active job")
                    except IntegrityError:
                        await session.rollback()

                # Owning manager can view job list and details; site engineer gets 403
                list_resp = await client.get(
                    f"/api/projects/{project_id}/analysis-jobs",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert list_resp.status_code == 200
                assert [item["id"] for item in list_resp.json()] == [job_id]

                get_resp = await client.get(
                    f"/api/projects/{project_id}/analysis-jobs/{job_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert get_resp.status_code == 200
                assert get_resp.json()["status"] == "pending"

                assert (
                    await client.get(
                        f"/api/projects/{project_id}/analysis-jobs",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/analysis-jobs/{job_id}",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_unauthorized_and_cross_project_analysis_rejected(tmp_path, monkeypatch):
    """Verify role, ownership, and cross-project evidence checks on analysis endpoints."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm_1 = f"pm1_an_{suffix}"
    pm_2 = f"pm2_an_{suffix}"
    eng_1 = f"eng1_an_{suffix}"
    unassigned_eng = f"eng2_an_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(client, pm_1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm_2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng_1, "site_engineer")
                _, un_token = await _register_and_login(client, unassigned_eng, "site_engineer")

                p1_id, _, p1_ev_id = await _setup_evidence(client, pm1_token, eng1_id, eng1_token)
                p2_id, _, _ = await _setup_evidence(client, pm2_token, eng1_id, eng1_token)

                # Unauthenticated request -> 401
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{p1_ev_id}/analysis"
                    )
                ).status_code == 401

                # Manager cannot request analysis -> 403
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{p1_ev_id}/analysis",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 403

                # Unassigned engineer cannot request or view analysis -> 403
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{p1_ev_id}/analysis",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-jobs",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403

                # Other project manager cannot view P1 jobs -> 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-jobs",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # Cross-project evidence rejected -> 404
                assert (
                    await client.post(
                        f"/api/projects/{p2_id}/evidence/{p1_ev_id}/analysis",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 404
        finally:
            await _cleanup_users(pm_1, pm_2, eng_1, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())


def test_placeholder_provider_and_safe_failure_timestamps(tmp_path, monkeypatch):
    """Verify placeholder provider does not fake AI success and timestamps/failure are safe."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_ph_{suffix}"
    eng = f"eng_ph_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, _, evidence_id = await _setup_evidence(
                    client, pm_token, eng_id, eng_token
                )

                # Placeholder provider directly reports unconfigured AI
                placeholder = PlaceholderAnalysisProvider()
                async with AsyncSessionLocal() as session:
                    ev = await session.get(Evidence, evidence_id)
                    outcome = await placeholder.analyze_evidence(ev)
                    assert outcome.succeeded is False
                    assert outcome.message == "AI analysis not configured"
                    assert outcome.result_data is None

                # Create job via API and process it through PlaceholderAnalysisProvider
                job_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{evidence_id}/analysis",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert job_resp.status_code == 201
                job_id = job_resp.json()["id"]

                async with AsyncSessionLocal() as session:
                    processed = await process_analysis_job(session, job_id)
                    assert processed.status == "failed"
                    assert processed.failure_reason == "AI analysis not configured"
                    assert processed.started_at is not None
                    assert processed.completed_at is not None
                    assert processed.completed_at >= processed.started_at

                # Verify updated status via GET endpoint
                status_resp = await client.get(
                    f"/api/projects/{project_id}/analysis-jobs/{job_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert status_resp.status_code == 200
                status_data = status_resp.json()
                assert status_data["status"] == "failed"
                assert status_data["failure_reason"] == "AI analysis not configured"
                assert status_data["started_at"] is not None
                assert status_data["completed_at"] is not None

                # Once previous job failed, a new job can be requested; test safe exception handling
                retry_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{evidence_id}/analysis",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert retry_resp.status_code == 201
                retry_job_id = retry_resp.json()["id"]

                async with AsyncSessionLocal() as session:
                    crashed = await process_analysis_job(
                        session, retry_job_id, provider=_CrashingProvider()
                    )
                    assert crashed.status == "failed"
                    assert crashed.failure_reason == "Analysis processing failed safely."
                    assert "sensitive internal" not in crashed.failure_reason
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())
