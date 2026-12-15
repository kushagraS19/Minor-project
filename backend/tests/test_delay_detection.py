import asyncio
import uuid

import httpx
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.delay_assessment import DelayAssessment
from app.models.user import User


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


async def _create_project(client: httpx.AsyncClient, token: str, name: str) -> int:
    resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": name,
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-12-31",
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


async def _create_activity(
    client: httpx.AsyncClient,
    token: str,
    project_id: int,
    name: str,
    start_date: str = "2026-03-01",
    end_date: str = "2026-03-21",
    progress: float = 0.0,
) -> int:
    resp = await client.post(
        f"/api/projects/{project_id}/activities",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": name,
            "planned_start_date": start_date,
            "planned_end_date": end_date,
            "progress": progress,
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_delay_classification_statuses_calculations_and_fallback():
    """Verify all four statuses, lag >15%, past-due, and Activity.progress fallback."""
    suffix = _unique_suffix()
    pm = f"pm_del_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                project_id = await _create_project(client, pm_token, "Delay Rules Site")

                # 20-day schedule: 2026-03-01 to 2026-03-21
                # On 2026-03-11 (day 10 of 20), expected_progress = 50.0%
                act_future = await _create_activity(
                    client, pm_token, project_id, "Future Task", "2026-04-01", "2026-04-20"
                )
                act_on_track = await _create_activity(
                    client, pm_token, project_id, "On Track Task", "2026-03-01", "2026-03-21", 48.0
                )
                act_at_risk = await _create_activity(
                    client, pm_token, project_id, "At Risk Task", "2026-03-01", "2026-03-21", 40.0
                )
                act_lag_delayed = await _create_activity(
                    client, pm_token, project_id, "Lagged Task", "2026-03-01", "2026-03-21", 20.0
                )
                act_past_due = await _create_activity(
                    client, pm_token, project_id, "Past Due Task", "2026-02-01", "2026-03-05", 80.0
                )

                # 1. not_yet_due (no ProgressRecord -> Activity.progress fallback)
                resp_future = await client.post(
                    f"/api/projects/{project_id}/activities/{act_future}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert resp_future.status_code == 201
                data_future = resp_future.json()
                assert data_future["status"] == "not_yet_due"
                assert data_future["expected_progress"] == 0.0
                assert data_future["actual_progress"] == 0.0
                assert data_future["variance_days"] == 0
                assert "Activity.progress fallback" in data_future["explanation"]

                # 2. on_track (expected 50%, actual 48% -> gap 2% <= 5%)
                resp_on_track = await client.post(
                    f"/api/projects/{project_id}/activities/{act_on_track}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert resp_on_track.status_code == 201
                data_on_track = resp_on_track.json()
                assert data_on_track["status"] == "on_track"
                assert data_on_track["expected_progress"] == 50.0
                assert data_on_track["progress_gap"] == 2.0
                assert data_on_track["variance_days"] == 0

                # 3. at_risk (expected 50%, actual 40% -> gap 10%, variance 2 days)
                resp_at_risk = await client.post(
                    f"/api/projects/{project_id}/activities/{act_at_risk}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert resp_at_risk.status_code == 201
                data_at_risk = resp_at_risk.json()
                assert data_at_risk["status"] == "at_risk"
                assert data_at_risk["progress_gap"] == 10.0
                assert data_at_risk["variance_days"] == 2

                # 4. delayed via mid-schedule lag > 15% (expected 50%, actual 20% -> gap 30%, variance 6 days)
                resp_lag = await client.post(
                    f"/api/projects/{project_id}/activities/{act_lag_delayed}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert resp_lag.status_code == 201
                data_lag = resp_lag.json()
                assert data_lag["status"] == "delayed"
                assert data_lag["progress_gap"] == 30.0
                assert data_lag["variance_days"] == 6

                # 5. delayed via past planned_end_date (2026-03-11 - 2026-03-05 = 6 days)
                resp_past = await client.post(
                    f"/api/projects/{project_id}/activities/{act_past_due}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert resp_past.status_code == 201
                data_past = resp_past.json()
                assert data_past["status"] == "delayed"
                assert data_past["expected_progress"] == 100.0
                assert data_past["progress_gap"] == 20.0
                assert data_past["variance_days"] == 6
        finally:
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(run())


def test_latest_progress_record_bulk_evaluate_and_history_preservation():
    """Verify latest ProgressRecord is used, bulk evaluate works, and history is preserved."""
    suffix = _unique_suffix()
    pm = f"pm_hist_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                project_id = await _create_project(client, pm_token, "Bulk Delay Site")
                act_id = await _create_activity(
                    client, pm_token, project_id, "Roofing", "2026-03-01", "2026-03-21", 0.0
                )

                # Confirm 20% first, evaluate on day 10 (expected 50% -> delayed)
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{act_id}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={"progress_percentage": 20.0},
                    )
                ).status_code == 201

                first_eval = await client.post(
                    f"/api/projects/{project_id}/delay-assessments/evaluate",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert first_eval.status_code == 201
                first_item = first_eval.json()[0]
                assert first_item["status"] == "delayed"
                assert first_item["actual_progress"] == 20.0
                assert "ProgressRecord" in first_item["explanation"]

                # Confirm newer progress 48% -> latest ProgressRecord makes activity on_track
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{act_id}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={"progress_percentage": 48.0},
                    )
                ).status_code == 201

                second_eval = await client.post(
                    f"/api/projects/{project_id}/activities/{act_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"evaluation_date": "2026-03-11"},
                )
                assert second_eval.status_code == 201
                second_item = second_eval.json()
                assert second_item["status"] == "on_track"
                assert second_item["actual_progress"] == 48.0
                assert second_item["variance_days"] == 0

                # Both historical assessments preserved; latest returns second_item
                hist_resp = await client.get(
                    f"/api/projects/{project_id}/delay-assessments",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert hist_resp.status_code == 200
                assert [a["status"] for a in hist_resp.json()] == ["delayed", "on_track"]

                latest_resp = await client.get(
                    f"/api/projects/{project_id}/activities/{act_id}/delay-assessments/latest",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert latest_resp.status_code == 200
                assert latest_resp.json()["id"] == second_item["id"]
                assert latest_resp.json()["status"] == "on_track"
        finally:
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(run())


def test_delay_permissions_cross_project_and_db_constraints():
    """Verify role/ownership permissions, cross-project 404, and DB check constraints."""
    suffix = _unique_suffix()
    pm_1 = f"pm1_dp_{suffix}"
    pm_2 = f"pm2_dp_{suffix}"
    eng_1 = f"eng1_dp_{suffix}"
    unassigned_eng = f"eng2_dp_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(client, pm_1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm_2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng_1, "site_engineer")
                _, un_token = await _register_and_login(client, unassigned_eng, "site_engineer")

                p1_id = await _create_project(client, pm1_token, "P1 Delay")
                p2_id = await _create_project(client, pm2_token, "P2 Delay")
                p1_act_id = await _create_activity(client, pm1_token, p1_id, "P1 Task")

                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"engineer_id": eng1_id},
                    )
                ).status_code == 201

                # Assigned engineer cannot trigger evaluations -> 403
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/activities/{p1_act_id}/delay-assessment",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/delay-assessments/evaluate",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403

                # Owner manager triggers assessment
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/activities/{p1_act_id}/delay-assessment",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 201

                # Assigned engineer CANNOT view manager-only delay assessments -> 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/delay-assessments",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/activities/{p1_act_id}/delay-assessments/latest",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403

                # Unassigned engineer and non-owner manager rejected -> 403
                for bad_token in (un_token, pm2_token):
                    assert (
                        await client.get(
                            f"/api/projects/{p1_id}/delay-assessments",
                            headers={"Authorization": f"Bearer {bad_token}"},
                        )
                    ).status_code == 403
                    assert (
                        await client.get(
                            f"/api/projects/{p1_id}/activities/{p1_act_id}/delay-assessments/latest",
                            headers={"Authorization": f"Bearer {bad_token}"},
                        )
                    ).status_code == 403
                    assert (
                        await client.post(
                            f"/api/projects/{p1_id}/activities/{p1_act_id}/delay-assessment",
                            headers={"Authorization": f"Bearer {bad_token}"},
                        )
                    ).status_code == 403

                # Cross-project activity -> 404
                assert (
                    await client.post(
                        f"/api/projects/{p2_id}/activities/{p1_act_id}/delay-assessment",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        f"/api/projects/{p2_id}/activities/{p1_act_id}/delay-assessments/latest",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 404

                # DB check constraints reject invalid status and negative variance_days
                async with AsyncSessionLocal() as session:
                    session.add(
                        DelayAssessment(
                            project_id=p1_id,
                            activity_id=p1_act_id,
                            variance_days=0,
                            status="invalid_status",
                        )
                    )
                    try:
                        await session.commit()
                        raise AssertionError("Expected IntegrityError for invalid delay status")
                    except IntegrityError:
                        await session.rollback()

                    session.add(
                        DelayAssessment(
                            project_id=p1_id,
                            activity_id=p1_act_id,
                            variance_days=-2,
                            status="on_track",
                        )
                    )
                    try:
                        await session.commit()
                        raise AssertionError("Expected IntegrityError for negative variance_days")
                    except IntegrityError:
                        await session.rollback()
        finally:
            await _cleanup_users(pm_1, pm_2, eng_1, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())
