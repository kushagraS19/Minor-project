import asyncio
import uuid

import httpx
from sqlalchemy import delete

from app.core.config import settings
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


async def _setup_project_with_location(
    client: httpx.AsyncClient,
    pm_token: str,
    eng_id: int,
    site_lat: float | None = 28.6139,
    site_lon: float | None = 77.2090,
    radius_meters: float = 200.0,
) -> tuple[int, int]:
    payload = {
        "name": f"Geo Site {_unique_suffix()}",
        "planned_start_date": "2026-01-01",
        "planned_end_date": "2026-12-31",
        "geofence_radius_meters": radius_meters,
    }
    if site_lat is not None and site_lon is not None:
        payload["site_latitude"] = site_lat
        payload["site_longitude"] = site_lon

    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json=payload,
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
            "name": "Foundation Pouring",
            "planned_start_date": "2026-02-01",
            "planned_end_date": "2026-02-15",
        },
    )
    assert act_resp.status_code == 201
    return project_id, act_resp.json()["id"]


def test_evidence_inside_and_outside_geofence(tmp_path, monkeypatch):
    """Verify Haversine geofence check sets verified vs outside_geofence and exposes details."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_geo_{suffix}"
    eng = f"eng_geo_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id = await _setup_project_with_location(
                    client,
                    pm_token,
                    eng_id,
                    site_lat=28.6139,
                    site_lon=77.2090,
                    radius_meters=200.0,
                )

                # ~55 meters away -> inside 200m geofence
                inside_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6144",
                        "longitude": "77.2090",
                    },
                    files={"file": ("inside.jpg", b"inside-bytes", "image/jpeg")},
                )
                assert inside_resp.status_code == 201
                inside_data = inside_resp.json()
                assert inside_data["location_verification_status"] == "verified"
                assert inside_data["distance_meters"] is not None
                assert 0 <= inside_data["distance_meters"] <= 200.0
                assert inside_data["latitude"] == 28.6144
                assert inside_data["longitude"] == 77.2090

                # ~1.1 km away -> outside 200m geofence
                outside_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T11:00:00Z",
                        "latitude": "28.6239",
                        "longitude": "77.2090",
                    },
                    files={"file": ("outside.jpg", b"outside-bytes", "image/jpeg")},
                )
                assert outside_resp.status_code == 201
                outside_data = outside_resp.json()
                assert outside_data["location_verification_status"] == "outside_geofence"
                assert outside_data["distance_meters"] is not None
                assert outside_data["distance_meters"] > 200.0

                # Manager can view and filter verification results
                verified_only = await client.get(
                    f"/api/projects/{project_id}/evidence",
                    params={"location_verification_status": "verified"},
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert verified_only.status_code == 200
                assert [item["id"] for item in verified_only.json()] == [inside_data["id"]]

                outside_only = await client.get(
                    f"/api/projects/{project_id}/evidence",
                    params={"location_verification_status": "outside_geofence"},
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert outside_only.status_code == 200
                assert [item["id"] for item in outside_only.json()] == [outside_data["id"]]
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_missing_and_invalid_evidence_coordinates_marked_unverified(tmp_path, monkeypatch):
    """Verify missing or invalid evidence GPS coordinates are stored as unverified."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_unv_{suffix}"
    eng = f"eng_unv_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id = await _setup_project_with_location(
                    client, pm_token, eng_id
                )

                # Missing coordinates -> unverified
                missing_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                    },
                    files={"file": ("no_gps.jpg", b"no-gps-bytes", "image/jpeg")},
                )
                assert missing_resp.status_code == 201
                missing_data = missing_resp.json()
                assert missing_data["latitude"] is None
                assert missing_data["longitude"] is None
                assert missing_data["distance_meters"] is None
                assert missing_data["location_verification_status"] == "unverified"

                # Invalid out-of-range coordinates -> preserved and marked unverified
                invalid_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:45:00Z",
                        "latitude": "95.0",
                        "longitude": "200.0",
                    },
                    files={"file": ("bad_gps.jpg", b"bad-gps-bytes", "image/jpeg")},
                )
                assert invalid_resp.status_code == 201
                invalid_data = invalid_resp.json()
                assert invalid_data["latitude"] == 95.0
                assert invalid_data["longitude"] == 200.0
                assert invalid_data["distance_meters"] is None
                assert invalid_data["location_verification_status"] == "unverified"
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_manager_updates_site_coordinates_and_engineer_cannot(tmp_path, monkeypatch):
    """Verify manager can update project coordinates/radius while engineer gets 403."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_loc_{suffix}"
    other_pm = f"pm2_loc_{suffix}"
    eng = f"eng_loc_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                _, other_pm_token = await _register_and_login(client, other_pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id = await _setup_project_with_location(
                    client, pm_token, eng_id, site_lat=None, site_lon=None
                )

                # Invalid site coordinates rejected with 422
                bad_site = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"site_latitude": 91.0, "site_longitude": 77.2},
                )
                assert bad_site.status_code == 422

                # Engineer and non-owner manager cannot modify site coordinates
                eng_patch = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    json={"site_latitude": 19.0760, "site_longitude": 72.8777},
                )
                assert eng_patch.status_code == 403

                other_patch = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {other_pm_token}"},
                    json={"site_latitude": 19.0760, "site_longitude": 72.8777},
                )
                assert other_patch.status_code == 403

                # Owner manager sets site coordinates and geofence radius
                ok_patch = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "site_latitude": 19.0760,
                        "site_longitude": 72.8777,
                        "geofence_radius_meters": 150.0,
                    },
                )
                assert ok_patch.status_code == 200
                updated = ok_patch.json()
                assert updated["site_latitude"] == 19.0760
                assert updated["site_longitude"] == 72.8777
                assert updated["geofence_radius_meters"] == 150.0

                # Subsequent upload near updated site coordinates is verified
                ev_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T12:00:00Z",
                        "latitude": "19.0761",
                        "longitude": "72.8777",
                    },
                    files={"file": ("mumbai.jpg", b"mumbai-bytes", "image/jpeg")},
                )
                assert ev_resp.status_code == 201
                assert ev_resp.json()["location_verification_status"] == "verified"
        finally:
            await _cleanup_users(pm, other_pm, eng)
            await engine.dispose()

    asyncio.run(run())
