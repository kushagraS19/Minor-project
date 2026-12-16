import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import delete

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.analysis_job import AnalysisJob
from app.models.user import User
from app.services.analysis_service import process_analysis_job
from app.services.progress_service import (
    InvalidAnalysisProgressError,
    create_ai_progress_record,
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


async def _setup_project_activity_and_evidence(
    client: httpx.AsyncClient,
    pm_token: str,
    eng_id: int,
    eng_token: str,
) -> tuple[int, int, int]:
    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": f"Progress Site {_unique_suffix()}",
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
            "name": "Plastering",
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
        files={"file": ("plaster.jpg", b"jpeg-bytes", "image/jpeg")},
    )
    assert ev_resp.status_code == 201
    return project_id, activity_id, ev_resp.json()["id"]


def test_manager_confirms_progress_and_history_is_preserved(tmp_path, monkeypatch):
    """Verify manager confirmations record user ID, preserve history, and allow assigned reads."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_prog_{suffix}"
    eng = f"eng_prog_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                pm_id, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id, evidence_id = await _setup_project_activity_and_evidence(
                    client, pm_token, eng_id, eng_token
                )

                first_resp = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "progress_percentage": 30.0,
                        "remaining_work_estimate": "70% wall plastering remaining",
                        "evidence_id": evidence_id,
                        "notes": "First coat verified",
                    },
                )
                assert first_resp.status_code == 201
                first = first_resp.json()
                assert first["source"] == "manual_confirmation"
                assert first["recorded_by_id"] == pm_id
                assert first["evidence_id"] == evidence_id
                assert first["analysis_job_id"] is None
                assert first["confidence_score"] is None
                assert first["progress_percentage"] == 30.0

                second_resp = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "progress_percentage": 75.5,
                        "remaining_work_estimate": "24.5% remaining",
                        "notes": "Second inspection",
                    },
                )
                assert second_resp.status_code == 201

                # Owning manager sees full preserved history and latest record; engineer gets 403
                hist_resp = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert hist_resp.status_code == 200
                hist = hist_resp.json()
                assert [item["progress_percentage"] for item in hist] == [30.0, 75.5]
                assert all(item["source"] == "manual_confirmation" for item in hist)

                latest_resp = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert latest_resp.status_code == 200
                assert latest_resp.json()["progress_percentage"] == 75.5

                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403

                # Activity progress summary also reflects latest confirmed value
                act_resp = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert act_resp.status_code == 200
                assert act_resp.json()["progress"] == 75.5
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_progress_permissions_and_invalid_percentages(tmp_path, monkeypatch):
    """Verify engineer cannot confirm, unassigned cannot view, and invalid percentages fail."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm_1 = f"pm1_pp_{suffix}"
    pm_2 = f"pm2_pp_{suffix}"
    eng_1 = f"eng1_pp_{suffix}"
    unassigned_eng = f"eng2_pp_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(client, pm_1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm_2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng_1, "site_engineer")
                _, un_token = await _register_and_login(client, unassigned_eng, "site_engineer")

                project_id, activity_id, _ = await _setup_project_activity_and_evidence(
                    client, pm1_token, eng1_id, eng1_token
                )

                # Assigned engineer cannot confirm progress -> 403
                eng_confirm = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    json={"progress_percentage": 40.0},
                )
                assert eng_confirm.status_code == 403

                # Non-owner manager cannot confirm or view progress -> 403
                pm2_confirm = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                    json={"progress_percentage": 40.0},
                )
                assert pm2_confirm.status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # Unassigned engineer cannot view progress history or latest -> 403
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403

                # Invalid percentages rejected with 422
                for bad_pct in (-1.0, 100.1):
                    bad_resp = await client.post(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"progress_percentage": bad_pct},
                    )
                    assert bad_resp.status_code == 422
        finally:
            await _cleanup_users(pm_1, pm_2, eng_1, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())


def test_ai_progress_blocked_for_placeholder_and_incomplete_jobs(tmp_path, monkeypatch):
    """Verify AI progress cannot be created from placeholder or incomplete analysis jobs."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_ai_p_{suffix}"
    eng = f"eng_ai_p_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id, evidence_id = await _setup_project_activity_and_evidence(
                    client, pm_token, eng_id, eng_token
                )

                job_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{evidence_id}/analysis",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert job_resp.status_code == 201
                job_id = job_resp.json()["id"]

                # Pending placeholder job cannot create AI progress
                async with AsyncSessionLocal() as session:
                    try:
                        await create_ai_progress_record(session, job_id, 50.0, confidence_score=0.8)
                        raise AssertionError("Expected InvalidAnalysisProgressError for pending placeholder")
                    except InvalidAnalysisProgressError:
                        pass

                # Processed placeholder job (failed) cannot create AI progress
                async with AsyncSessionLocal() as session:
                    processed = await process_analysis_job(session, job_id)
                    assert processed.status == "failed"
                    try:
                        await create_ai_progress_record(session, job_id, 50.0, confidence_score=0.8)
                        raise AssertionError("Expected InvalidAnalysisProgressError for placeholder job")
                    except InvalidAnalysisProgressError:
                        pass

                # Even if a placeholder job were marked completed, placeholder provider is rejected
                async with AsyncSessionLocal() as session:
                    placeholder_completed = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="placeholder",
                    )
                    session.add(placeholder_completed)
                    await session.commit()
                    await session.refresh(placeholder_completed)

                    try:
                        await create_ai_progress_record(
                            session, placeholder_completed.id, 50.0, confidence_score=0.9
                        )
                        raise AssertionError("Expected InvalidAnalysisProgressError for placeholder provider")
                    except InvalidAnalysisProgressError:
                        pass
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_latest_progress_prefers_manual_confirmation_and_falls_back_to_ai(
    tmp_path, monkeypatch
):
    """Verify GET .../progress/latest returns latest manual confirmation or falls back to latest AI estimate."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_lp_{suffix}"
    other_pm = f"pm2_lp_{suffix}"
    eng = f"eng_lp_{suffix}"
    unassigned_eng = f"ueng_lp_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                _, other_pm_token = await _register_and_login(
                    client, other_pm, "project_manager"
                )
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                _, un_token = await _register_and_login(
                    client, unassigned_eng, "site_engineer"
                )

                project_id, activity_id, evidence_id = await _setup_project_activity_and_evidence(
                    client, pm_token, eng_id, eng_token
                )
                other_project_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {other_pm_token}"},
                    json={
                        "name": f"Other LP Site {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                    },
                )
                assert other_project_resp.status_code == 201
                other_project_id = other_project_resp.json()["id"]

                # Empty activity -> 404
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {pm_token}"},
                    )
                ).status_code == 404

                # Case 1: Only AI estimates exist -> returns the latest AI estimate
                async with AsyncSessionLocal() as session:
                    ai_job_1 = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="gemini-vision",
                    )
                    ai_job_2 = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="gemini-vision",
                    )
                    session.add_all([ai_job_1, ai_job_2])
                    await session.commit()
                    await session.refresh(ai_job_1)
                    await session.refresh(ai_job_2)

                    await create_ai_progress_record(
                        session, ai_job_1.id, 32.0, confidence_score=0.75, notes="AI v1"
                    )
                    ai_rec_2 = await create_ai_progress_record(
                        session, ai_job_2.id, 48.0, confidence_score=0.82, notes="AI v2"
                    )
                    ai_rec_2_id = ai_rec_2.id

                latest_ai = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert latest_ai.status_code == 200
                data = latest_ai.json()
                assert data["id"] == ai_rec_2_id
                assert data["source"] == "ai_estimate"
                assert data["progress_percentage"] == 48.0
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403

                # Case 2: Manager confirmation exists + newer AI estimate arrives -> latest stays manual_confirmation
                confirm_resp = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"progress_percentage": 40.0, "notes": "Manager verified 40%"},
                )
                assert confirm_resp.status_code == 201
                manual_id = confirm_resp.json()["id"]

                async with AsyncSessionLocal() as session:
                    ai_job_3 = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="gemini-vision",
                    )
                    session.add(ai_job_3)
                    await session.commit()
                    await session.refresh(ai_job_3)

                    await create_ai_progress_record(
                        session, ai_job_3.id, 78.0, confidence_score=0.90, notes="Newer AI v3"
                    )

                latest_manual = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert latest_manual.status_code == 200
                manual_data = latest_manual.json()
                assert manual_data["id"] == manual_id
                assert manual_data["source"] == "manual_confirmation"
                assert manual_data["progress_percentage"] == 40.0

                # Preserves existing authorization and cross-project isolation
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{other_project_id}/activities/{activity_id}/progress/latest",
                        headers={"Authorization": f"Bearer {other_pm_token}"},
                    )
                ).status_code == 404
        finally:
            await _cleanup_users(pm, other_pm, eng, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())


def test_manager_approval_correction_rejection_and_delay_gating(tmp_path, monkeypatch):
    """Verify AI estimates stay pending until manager review, and only approved progress affects reports/delays."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_apv_{suffix}"
    other_pm = f"pm2_apv_{suffix}"
    eng = f"eng_apv_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                pm_id, pm_token = await _register_and_login(client, pm, "project_manager")
                _, other_pm_token = await _register_and_login(client, other_pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")

                project_id, activity_id, evidence_id = await _setup_project_activity_and_evidence(
                    client, pm_token, eng_id, eng_token
                )

                # Create 2 completed AI jobs so we can test rejection + approval/correction
                async with AsyncSessionLocal() as session:
                    job_reject = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="gemini-vision",
                    )
                    job_approve = AnalysisJob(
                        evidence_id=evidence_id,
                        project_id=project_id,
                        activity_id=activity_id,
                        requested_by_id=eng_id,
                        status="completed",
                        provider_name="gemini-vision",
                    )
                    session.add_all([job_reject, job_approve])
                    await session.commit()
                    await session.refresh(job_reject)
                    await session.refresh(job_approve)

                    ai_reject = await create_ai_progress_record(
                        session, job_reject.id, 90.0, confidence_score=0.88, notes="AI est 1"
                    )
                    ai_approve = await create_ai_progress_record(
                        session, job_approve.id, 72.0, confidence_score=0.91, notes="AI est 2"
                    )
                    ai_reject_id = ai_reject.id
                    ai_approve_id = ai_approve.id
                    assert ai_reject.approval_status == "pending_approval"
                    assert ai_approve.approval_status == "pending_approval"

                # Before manager review: schedule comparison & delay evaluation exclude unapproved AI estimate
                comp_pending = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    params={"evaluation_date": "2026-06-15"},
                )
                assert comp_pending.status_code == 200
                comp_item_pending = comp_pending.json()["activities"][0]
                assert comp_item_pending["actual_progress"] == pytest.approx(0.0)
                assert comp_item_pending["ai_estimated_progress"] == pytest.approx(72.0)
                assert comp_item_pending["ai_approval_status"] == "pending_approval"

                delay_pending = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-06-15"},
                )
                assert delay_pending.status_code in (200, 201)
                assert delay_pending.json()["actual_progress"] == pytest.approx(0.0)

                # Site engineer & other manager cannot review AI estimates
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/{ai_reject_id}/review",
                        headers={"Authorization": f"Bearer {eng_token}"},
                        json={"decision": "approved"},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{activity_id}/progress/{ai_reject_id}/review",
                        headers={"Authorization": f"Bearer {other_pm_token}"},
                        json={"decision": "approved"},
                    )
                ).status_code == 403

                # Manager rejects the inflated 90% estimate -> still does NOT alter official progress/delays
                rej_resp = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/{ai_reject_id}/review",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"decision": "rejected", "notes": "Overestimated column completion."},
                )
                assert rej_resp.status_code == 200
                rej_body = rej_resp.json()
                assert rej_body["ai_record"]["approval_status"] == "rejected"
                assert rej_body["ai_record"]["reviewed_by_id"] == pm_id
                assert rej_body["ai_record"]["reviewed_at"] is not None
                assert rej_body["ai_record"]["approved_progress_percentage"] is None
                assert rej_body["approved_record"] is None

                delay_after_reject = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-06-15"},
                )
                assert delay_after_reject.status_code in (200, 201)
                assert delay_after_reject.json()["actual_progress"] == pytest.approx(0.0)

                # Manager corrects 72% AI estimate -> 65% and records reviewer + timestamp
                corr_resp = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/progress/{ai_approve_id}/review",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "decision": "corrected",
                        "progress_percentage": 65.0,
                        "notes": "Verified on site; corrected from 72% to 65%.",
                    },
                )
                assert corr_resp.status_code == 200
                corr_body = corr_resp.json()
                assert corr_body["ai_record"]["approval_status"] == "corrected"
                assert corr_body["ai_record"]["reviewed_by_id"] == pm_id
                assert corr_body["ai_record"]["reviewed_at"] is not None
                assert corr_body["ai_record"]["approved_progress_percentage"] == pytest.approx(65.0)
                assert corr_body["ai_record"]["progress_percentage"] == pytest.approx(72.0)
                assert corr_body["approved_record"] is not None
                assert corr_body["approved_record"]["source"] == "manual_confirmation"
                assert corr_body["approved_record"]["progress_percentage"] == pytest.approx(65.0)
                assert corr_body["approved_record"]["evidence_id"] == evidence_id

                # Delay assessment & schedule comparison now use manager-approved 65.0%
                delay_after_approve = await client.post(
                    f"/api/projects/{project_id}/activities/{activity_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-06-15"},
                )
                assert delay_after_approve.status_code in (200, 201)
                assert delay_after_approve.json()["actual_progress"] == pytest.approx(65.0)

                comp_after = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    params={"evaluation_date": "2026-06-15"},
                )
                assert comp_after.status_code == 200
                comp_item_after = comp_after.json()["activities"][0]
                assert comp_item_after["actual_progress"] == pytest.approx(65.0)
                assert comp_item_after["ai_approval_status"] == "corrected"
        finally:
            await _cleanup_users(pm, other_pm, eng)
            await engine.dispose()

    asyncio.run(run())
