import asyncio
from io import BytesIO
import uuid

import httpx
from PIL import Image
from sqlalchemy import delete

from app.core.config import settings
from app.db.bootstrap_admin import ensure_super_admin
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.user import User


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


def _make_jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), color=(140, 120, 100)).save(buf, format="JPEG")
    return buf.getvalue()


def test_super_admin_auth_permissions_and_platform_visibility(tmp_path, monkeypatch):
    """Verify super_admin auth, admin API authorization, cross-project visibility, and PM/engineer isolation."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    admin_user = f"sa_{suffix}"
    admin_email = f"{admin_user}@example.com"
    admin_pw = f"AdminPass_{suffix}!"

    pm1 = f"sapm1_{suffix}"
    pm2 = f"sapm2_{suffix}"
    eng = f"saeng_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Public registration cannot self-assign super_admin role
                bad_reg = await client.post(
                    "/api/auth/register",
                    json={
                        "username": f"bad_{suffix}",
                        "email": f"bad_{suffix}@example.com",
                        "password": "StrongPassword123!",
                        "role": "super_admin",
                    },
                )
                assert bad_reg.status_code == 422

                # 2. Bootstrap super_admin and create two separate managers + one engineer
                await ensure_super_admin(admin_email, admin_pw, admin_user)

                for uname, role in (
                    (pm1, "project_manager"),
                    (pm2, "project_manager"),
                    (eng, "site_engineer"),
                ):
                    r = await client.post(
                        "/api/auth/register",
                        json={
                            "username": uname,
                            "email": f"{uname}@example.com",
                            "password": "StrongPassword123!",
                            "role": role,
                        },
                    )
                    assert r.status_code == 201

                sa_tok = (
                    await client.post(
                        "/api/auth/login",
                        json={"email": admin_email, "password": admin_pw},
                    )
                ).json()["access_token"]
                pm1_tok = (
                    await client.post(
                        "/api/auth/login",
                        json={"email": f"{pm1}@example.com", "password": "StrongPassword123!"},
                    )
                ).json()["access_token"]
                pm2_tok = (
                    await client.post(
                        "/api/auth/login",
                        json={"email": f"{pm2}@example.com", "password": "StrongPassword123!"},
                    )
                ).json()["access_token"]
                eng_resp = await client.post(
                    "/api/auth/login",
                    json={"email": f"{eng}@example.com", "password": "StrongPassword123!"},
                )
                eng_tok = eng_resp.json()["access_token"]

                sa_me = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert sa_me.status_code == 200
                assert sa_me.json()["role"] == "super_admin"

                eng_id = (
                    await client.get(
                        "/api/auth/me",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                    )
                ).json()["id"]

                # 3. Create one project per manager, assign engineer to PM1 project, upload schedule + evidence + delay
                p1 = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": f"Admin Scope P1 {suffix}",
                            "location": "Indore",
                            "planned_start_date": "2026-10-01",
                            "planned_end_date": "2027-02-01",
                            "site_latitude": 22.75,
                            "site_longitude": 75.89,
                            "geofence_radius_meters": 150.0,
                            "status": "active",
                        },
                    )
                ).json()
                p2 = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm2_tok}"},
                        json={
                            "name": f"Admin Scope P2 {suffix}",
                            "location": "Bhopal",
                            "planned_start_date": "2026-11-01",
                            "planned_end_date": "2027-03-01",
                            "status": "active",
                        },
                    )
                ).json()

                assert (
                    await client.post(
                        f"/api/projects/{p1['id']}/assignments",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                act1 = (
                    await client.post(
                        f"/api/projects/{p1['id']}/activities",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": "Foundation Pour",
                            "planned_start_date": "2026-10-05",
                            "planned_end_date": "2026-10-20",
                            "progress": 50.0,
                            "status": "in_progress",
                        },
                    )
                ).json()

                ev1 = (
                    await client.post(
                        f"/api/projects/{p1['id']}/evidence",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                        data={
                            "activity_id": str(act1["id"]),
                            "captured_at": "2026-10-12T09:00:00Z",
                            "latitude": "22.75",
                            "longitude": "75.89",
                            "gps_accuracy_meters": "10.0",
                        },
                        files={"file": ("site.jpg", _make_jpeg_bytes(), "image/jpeg")},
                    )
                ).json()

                assert (
                    await client.post(
                        f"/api/projects/{p1['id']}/activities/{act1['id']}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"progress_percentage": 60.0, "notes": "Verified pour"},
                    )
                ).status_code == 201

                assert (
                    await client.post(
                        f"/api/projects/{p1['id']}/activities/{act1['id']}/delay-assessment",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"evaluation_date": "2026-10-25"},
                    )
                ).status_code in (200, 201)

                # 4. Authorization matrix: unauthenticated=401, PM & Engineer=403 on every admin route
                admin_paths = [
                    "/api/admin/overview",
                    "/api/admin/users",
                    "/api/admin/projects",
                    f"/api/admin/projects/{p1['id']}",
                    "/api/admin/schedules",
                    "/api/admin/evidence",
                    f"/api/admin/evidence/{ev1['id']}/download",
                    "/api/admin/analyses",
                    "/api/admin/progress",
                    "/api/admin/delays",
                    "/api/admin/activity-logs",
                ]
                for path in admin_paths:
                    assert (await client.get(path)).status_code == 401
                    assert (
                        await client.get(path, headers={"Authorization": f"Bearer {pm1_tok}"})
                    ).status_code == 403
                    assert (
                        await client.get(path, headers={"Authorization": f"Bearer {eng_tok}"})
                    ).status_code == 403

                # 5. Super Admin must NOT be treated as ordinary PM or Site Engineer on workspace endpoints
                for non_admin_route in (
                    "/api/projects",
                    "/api/projects/assigned",
                    f"/api/projects/{p1['id']}",
                ):
                    assert (
                        await client.get(
                            non_admin_route,
                            headers={"Authorization": f"Bearer {sa_tok}"},
                        )
                    ).status_code == 403

                assert (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {sa_tok}"},
                        json={
                            "name": "Blocked SA Project",
                            "planned_start_date": "2026-11-01",
                            "planned_end_date": "2027-01-01",
                        },
                    )
                ).status_code == 403

                # 6. Super Admin sees platform-wide data across both managers' projects
                overview = await client.get(
                    "/api/admin/overview",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert overview.status_code == 200
                ov_data = overview.json()
                assert ov_data["total_users"] >= 4
                assert ov_data["total_super_admins"] >= 1
                assert ov_data["total_projects"] >= 2

                projects_resp = await client.get(
                    "/api/admin/projects?page=1&page_size=100",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert projects_resp.status_code == 200
                returned_ids = {item["id"] for item in projects_resp.json()["items"]}
                assert {p1["id"], p2["id"]}.issubset(returned_ids)

                detail_p2 = await client.get(
                    f"/api/admin/projects/{p2['id']}",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert detail_p2.status_code == 200
                assert detail_p2.json()["project"]["owner"]["username"] == pm2

                ev_dl = await client.get(
                    f"/api/admin/evidence/{ev1['id']}/download",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert ev_dl.status_code == 200
                assert ev_dl.content == _make_jpeg_bytes()

                delays_resp = await client.get(
                    f"/api/admin/delays?project_id={p1['id']}",
                    headers={"Authorization": f"Bearer {sa_tok}"},
                )
                assert delays_resp.status_code == 200
                assert delays_resp.json()["total"] == 1
        finally:
            await _cleanup_users(admin_user, pm1, pm2, eng)
            await engine.dispose()

    asyncio.run(run())
