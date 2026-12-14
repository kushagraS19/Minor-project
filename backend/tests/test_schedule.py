import asyncio
import uuid

import httpx
from sqlalchemy import delete

from app.db.database import AsyncSessionLocal, engine
from app.main import app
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


def test_manager_activity_crud():
    """Verify owning project manager can create, view, update, and delete activities."""
    suffix = _unique_suffix()
    pm = f"pm_act_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                project_id = await _create_project(client, pm_token, "Tower Schedule")

                create_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Foundation Excavation",
                        "description": "Deep footing excavation",
                        "planned_start_date": "2026-02-01",
                        "planned_end_date": "2026-02-20",
                        "progress": 10.0,
                        "status": "in_progress",
                    },
                )
                assert create_resp.status_code == 201
                activity = create_resp.json()
                activity_id = activity["id"]
                assert activity["project_id"] == project_id
                assert activity["name"] == "Foundation Excavation"
                assert activity["progress"] == 10.0
                assert activity["status"] == "in_progress"

                list_resp = await client.get(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert list_resp.status_code == 200
                assert [item["id"] for item in list_resp.json()] == [activity_id]

                get_resp = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert get_resp.status_code == 200
                assert get_resp.json()["id"] == activity_id

                update_resp = await client.patch(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "progress": 65.5,
                        "status": "in_progress",
                        "planned_end_date": "2026-02-25",
                    },
                )
                assert update_resp.status_code == 200
                updated = update_resp.json()
                assert updated["progress"] == 65.5
                assert updated["planned_end_date"] == "2026-02-25"

                del_resp = await client.delete(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert del_resp.status_code == 200

                after_del = await client.get(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert after_del.status_code == 200
                assert after_del.json() == []
        finally:
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(run())


def test_engineer_can_view_assigned_activities_but_cannot_modify():
    """Verify assigned engineer can read activities/milestones but receives 403 on writes."""
    suffix = _unique_suffix()
    pm = f"pm_engview_{suffix}"
    eng = f"eng_view_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id = await _create_project(client, pm_token, "Assigned Site")

                assign_resp = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"engineer_id": eng_id},
                )
                assert assign_resp.status_code == 201

                act_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Steel Rebar Placement",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-15",
                    },
                )
                assert act_resp.status_code == 201
                activity_id = act_resp.json()["id"]

                eng_list = await client.get(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_list.status_code == 200
                assert [a["id"] for a in eng_list.json()] == [activity_id]

                eng_get = await client.get(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_get.status_code == 200

                eng_create = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    json={
                        "name": "Unauthorized Activity",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-05",
                    },
                )
                assert eng_create.status_code == 403

                eng_patch = await client.patch(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    json={"progress": 50.0},
                )
                assert eng_patch.status_code == 403

                eng_delete = await client.delete(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_delete.status_code == 403
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_unauthorized_project_and_cross_project_access_rejected():
    """Verify unassigned engineers, other managers, and cross-project IDs are rejected."""
    suffix = _unique_suffix()
    pm_1 = f"pm_sec1_{suffix}"
    pm_2 = f"pm_sec2_{suffix}"
    unassigned_eng = f"eng_un_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(client, pm_1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm_2, "project_manager")
                _, un_token = await _register_and_login(client, unassigned_eng, "site_engineer")

                p1_id = await _create_project(client, pm1_token, "Project One")
                p2_id = await _create_project(client, pm2_token, "Project Two")

                act_resp = await client.post(
                    f"/api/projects/{p1_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": "P1 Activity",
                        "planned_start_date": "2026-04-01",
                        "planned_end_date": "2026-04-10",
                    },
                )
                assert act_resp.status_code == 201
                p1_act_id = act_resp.json()["id"]

                ms_resp = await client.post(
                    f"/api/projects/{p1_id}/milestones",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"name": "P1 Milestone", "planned_date": "2026-04-15"},
                )
                assert ms_resp.status_code == 201
                p1_ms_id = ms_resp.json()["id"]

                # Unassigned engineer cannot view P1 activities or milestones
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/activities",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/milestones",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403

                # Other manager cannot view or modify P1 activities or milestones
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/activities",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        f"/api/projects/{p1_id}/activities/{p1_act_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                        json={"progress": 20.0},
                    )
                ).status_code == 403
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}/milestones/{p1_ms_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # Cross-project access (P1 item queried under P2 URL) returns 404
                assert (
                    await client.get(
                        f"/api/projects/{p2_id}/activities/{p1_act_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        f"/api/projects/{p2_id}/milestones/{p1_ms_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 404
        finally:
            await _cleanup_users(pm_1, pm_2, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())


def test_invalid_activity_dates_and_progress_rejected():
    """Verify invalid date ranges and out-of-range progress return HTTP 422."""
    suffix = _unique_suffix()
    pm = f"pm_val_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                project_id = await _create_project(client, pm_token, "Validation Project")

                bad_dates = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Bad Date Activity",
                        "planned_start_date": "2026-05-10",
                        "planned_end_date": "2026-05-01",
                    },
                )
                assert bad_dates.status_code == 422

                for bad_progress in (-1.0, 100.5):
                    bad_prog_resp = await client.post(
                        f"/api/projects/{project_id}/activities",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={
                            "name": "Bad Progress Activity",
                            "planned_start_date": "2026-05-01",
                            "planned_end_date": "2026-05-10",
                            "progress": bad_progress,
                        },
                    )
                    assert bad_prog_resp.status_code == 422

                valid_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Valid Activity",
                        "planned_start_date": "2026-05-05",
                        "planned_end_date": "2026-05-15",
                        "progress": 25.0,
                    },
                )
                assert valid_resp.status_code == 201
                activity_id = valid_resp.json()["id"]

                # Partial update moving end date before existing start date must fail
                bad_partial_date = await client.patch(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"planned_end_date": "2026-05-01"},
                )
                assert bad_partial_date.status_code == 422

                bad_update_prog = await client.patch(
                    f"/api/projects/{project_id}/activities/{activity_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"progress": 120.0},
                )
                assert bad_update_prog.status_code == 422
        finally:
            await _cleanup_users(pm)
            await engine.dispose()

    asyncio.run(run())


def test_milestone_crud_and_permissions():
    """Verify milestone CRUD by manager and read-only access for assigned engineer."""
    suffix = _unique_suffix()
    pm = f"pm_ms_{suffix}"
    eng = f"eng_ms_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id = await _create_project(client, pm_token, "Milestone Project")

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/assignments",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                create_ms = await client.post(
                    f"/api/projects/{project_id}/milestones",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Slab Pouring Complete",
                        "description": "First floor concrete slab",
                        "planned_date": "2026-06-15",
                        "status": "pending",
                    },
                )
                assert create_ms.status_code == 201
                ms = create_ms.json()
                ms_id = ms["id"]
                assert ms["name"] == "Slab Pouring Complete"
                assert ms["actual_date"] is None

                # Assigned engineer can list and view milestone, but cannot create/update/delete
                eng_list = await client.get(
                    f"/api/projects/{project_id}/milestones",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_list.status_code == 200
                assert [m["id"] for m in eng_list.json()] == [ms_id]

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/milestones",
                        headers={"Authorization": f"Bearer {eng_token}"},
                        json={"name": "Blocked", "planned_date": "2026-07-01"},
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        f"/api/projects/{project_id}/milestones/{ms_id}",
                        headers={"Authorization": f"Bearer {eng_token}"},
                        json={"status": "completed"},
                    )
                ).status_code == 403
                assert (
                    await client.delete(
                        f"/api/projects/{project_id}/milestones/{ms_id}",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 403

                # Owner manager updates and deletes milestone
                update_ms = await client.patch(
                    f"/api/projects/{project_id}/milestones/{ms_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"actual_date": "2026-06-16", "status": "completed"},
                )
                assert update_ms.status_code == 200
                assert update_ms.json()["actual_date"] == "2026-06-16"
                assert update_ms.json()["status"] == "completed"

                del_ms = await client.delete(
                    f"/api/projects/{project_id}/milestones/{ms_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert del_ms.status_code == 200

                after_del = await client.get(
                    f"/api/projects/{project_id}/milestones",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert after_del.status_code == 200
                assert after_del.json() == []
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())
