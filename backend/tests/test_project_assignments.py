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
    email: str,
    role: str,
    password: str = "StrongPassword123!",
) -> tuple[int, str]:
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
    token = login.json()["access_token"]
    return user_id, token


def test_manager_creates_and_lists_projects():
    """Verify a project manager can create projects and list only owned projects."""
    suffix = _unique_suffix()
    pm_1 = f"pm1_{suffix}"
    pm_2 = f"pm2_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                pm1_id, pm1_token = await _register_and_login(
                    client, pm_1, f"{pm_1}@example.com", "project_manager"
                )
                _, pm2_token = await _register_and_login(
                    client, pm_2, f"{pm_2}@example.com", "project_manager"
                )

                create_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": "Bridge Tower A",
                        "description": "Main structural construction",
                        "location": "Sector 14",
                        "planned_start_date": "2026-01-10",
                        "planned_end_date": "2026-06-30",
                    },
                )
                assert create_resp.status_code == 201
                project = create_resp.json()
                assert project["name"] == "Bridge Tower A"
                assert project["created_by_id"] == pm1_id
                assert project["status"] == "planned"

                pm1_list = await client.get(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert pm1_list.status_code == 200
                assert [p["id"] for p in pm1_list.json()] == [project["id"]]

                pm2_list = await client.get(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                )
                assert pm2_list.status_code == 200
                assert pm2_list.json() == []
        finally:
            await _cleanup_users(pm_1, pm_2)
            await engine.dispose()

    asyncio.run(run())


def test_manager_assigns_and_removes_engineer():
    """Verify manager can assign and remove a site engineer on an owned project."""
    suffix = _unique_suffix()
    pm = f"pm_assign_{suffix}"
    eng = f"eng_assign_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(
                    client, pm, f"{pm}@example.com", "project_manager"
                )
                eng_id, eng_token = await _register_and_login(
                    client, eng, f"{eng}@example.com", "site_engineer"
                )

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Metro Station Phase 1",
                        "planned_start_date": "2026-02-01",
                        "planned_end_date": "2026-08-01",
                    },
                )
                assert proj_resp.status_code == 201
                project_id = proj_resp.json()["id"]

                assign_resp = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"engineer_id": eng_id},
                )
                assert assign_resp.status_code == 201
                assignment = assign_resp.json()
                assert assignment["project_id"] == project_id
                assert assignment["engineer_id"] == eng_id

                assigned_list = await client.get(
                    "/api/projects/assigned",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert assigned_list.status_code == 200
                assert [p["id"] for p in assigned_list.json()] == [project_id]

                remove_resp = await client.delete(
                    f"/api/projects/{project_id}/assignments/{eng_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert remove_resp.status_code == 200

                assigned_after_remove = await client.get(
                    "/api/projects/assigned",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert assigned_after_remove.status_code == 200
                assert assigned_after_remove.json() == []
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_engineer_assigned_to_multiple_projects():
    """Verify a site engineer can be assigned to multiple projects."""
    suffix = _unique_suffix()
    pm = f"pm_multi_{suffix}"
    eng = f"eng_multi_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(
                    client, pm, f"{pm}@example.com", "project_manager"
                )
                eng_id, eng_token = await _register_and_login(
                    client, eng, f"{eng}@example.com", "site_engineer"
                )

                project_ids = []
                for idx in (1, 2):
                    proj_resp = await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={
                            "name": f"Highway Package {idx}",
                            "planned_start_date": "2026-03-01",
                            "planned_end_date": "2026-09-01",
                        },
                    )
                    assert proj_resp.status_code == 201
                    project_id = proj_resp.json()["id"]
                    project_ids.append(project_id)

                    assign_resp = await client.post(
                        f"/api/projects/{project_id}/assignments",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={"engineer_id": eng_id},
                    )
                    assert assign_resp.status_code == 201

                assigned_resp = await client.get(
                    "/api/projects/assigned",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert assigned_resp.status_code == 200
                assert [p["id"] for p in assigned_resp.json()] == project_ids
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_duplicate_assignment_and_non_engineer_rejected():
    """Verify duplicate assignments return 409 and assigning a manager returns 400."""
    suffix = _unique_suffix()
    pm_1 = f"pm_dup_{suffix}"
    pm_2 = f"pm_target_{suffix}"
    eng = f"eng_dup_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(
                    client, pm_1, f"{pm_1}@example.com", "project_manager"
                )
                pm2_id, _ = await _register_and_login(
                    client, pm_2, f"{pm_2}@example.com", "project_manager"
                )
                eng_id, _ = await _register_and_login(
                    client, eng, f"{eng}@example.com", "site_engineer"
                )

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={
                        "name": "Warehouse Annex",
                        "planned_start_date": "2026-04-01",
                        "planned_end_date": "2026-10-01",
                    },
                )
                assert proj_resp.status_code == 201
                project_id = proj_resp.json()["id"]

                first_assign = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"engineer_id": eng_id},
                )
                assert first_assign.status_code == 201

                dup_assign = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"engineer_id": eng_id},
                )
                assert dup_assign.status_code == 409

                assign_manager = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    json={"engineer_id": pm2_id},
                )
                assert assign_manager.status_code == 400
        finally:
            await _cleanup_users(pm_1, pm_2, eng)
            await engine.dispose()

    asyncio.run(run())


def test_role_and_ownership_permissions_enforced():
    """Verify engineers and non-owner managers cannot create projects or manage assignments."""
    suffix = _unique_suffix()
    owner_pm = f"pm_owner_{suffix}"
    other_pm = f"pm_other_{suffix}"
    eng = f"eng_perm_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, owner_token = await _register_and_login(
                    client, owner_pm, f"{owner_pm}@example.com", "project_manager"
                )
                _, other_token = await _register_and_login(
                    client, other_pm, f"{other_pm}@example.com", "project_manager"
                )
                eng_id, eng_token = await _register_and_login(
                    client, eng, f"{eng}@example.com", "site_engineer"
                )

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {owner_token}"},
                    json={
                        "name": "Hospital Wing",
                        "planned_start_date": "2026-05-01",
                        "planned_end_date": "2026-11-01",
                    },
                )
                assert proj_resp.status_code == 201
                project_id = proj_resp.json()["id"]

                # Engineer cannot create projects, list owned projects, or manage assignments
                eng_create = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    json={
                        "name": "Unauthorized Project",
                        "planned_start_date": "2026-05-01",
                        "planned_end_date": "2026-06-01",
                    },
                )
                assert eng_create.status_code == 403

                eng_list_owned = await client.get(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_list_owned.status_code == 403

                eng_assign = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    json={"engineer_id": eng_id},
                )
                assert eng_assign.status_code == 403

                eng_remove = await client.delete(
                    f"/api/projects/{project_id}/assignments/{eng_id}",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert eng_remove.status_code == 403

                # Manager cannot use engineer-only assigned projects endpoint
                pm_assigned = await client.get(
                    "/api/projects/assigned",
                    headers={"Authorization": f"Bearer {owner_token}"},
                )
                assert pm_assigned.status_code == 403

                # Non-owner manager cannot assign or remove on another manager's project
                other_assign = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {other_token}"},
                    json={"engineer_id": eng_id},
                )
                assert other_assign.status_code == 403

                other_remove = await client.delete(
                    f"/api/projects/{project_id}/assignments/{eng_id}",
                    headers={"Authorization": f"Bearer {other_token}"},
                )
                assert other_remove.status_code == 403
        finally:
            await _cleanup_users(owner_pm, other_pm, eng)
            await engine.dispose()

    asyncio.run(run())
