import asyncio
from pathlib import Path
import uuid

import httpx
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.evidence import Evidence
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
    radius_meters: float | None = None,
) -> tuple[int, int, dict]:
    payload = {
        "name": f"Geo Site {_unique_suffix()}",
        "location": "Sector 21, Gurugram",
        "planned_start_date": "2026-01-01",
        "planned_end_date": "2026-12-31",
    }
    if radius_meters is not None:
        payload["geofence_radius_meters"] = radius_meters
    if site_lat is not None and site_lon is not None:
        payload["site_latitude"] = site_lat
        payload["site_longitude"] = site_lon

    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json=payload,
    )
    assert proj_resp.status_code == 201
    proj_data = proj_resp.json()
    project_id = proj_data["id"]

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
    return project_id, act_resp.json()["id"], proj_data


def test_evidence_inside_verified_and_outside_rejected(tmp_path, monkeypatch):
    """Verify inside-geofence evidence succeeds while outside-geofence is strictly rejected."""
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
                project_id, activity_id, proj_data = await _setup_project_with_location(
                    client,
                    pm_token,
                    eng_id,
                    site_lat=28.6139,
                    site_lon=77.2090,
                )
                assert proj_data["geofence_radius_meters"] == 100.0

                # ~55.6 meters away with ±15m accuracy -> 55.6 + 15.0 <= 100.0 -> Verified
                inside_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6144",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "15.0",
                    },
                    files={"file": ("inside.jpg", b"inside-bytes", "image/jpeg")},
                )
                assert inside_resp.status_code == 201
                inside_data = inside_resp.json()
                assert inside_data["location_verification_status"] == "verified"
                assert inside_data["gps_accuracy_meters"] == 15.0
                assert inside_data["verified_at"] is not None
                assert inside_data["distance_meters"] is not None
                assert 0 <= inside_data["distance_meters"] <= 100.0
                assert inside_data["latitude"] == 28.6144
                assert inside_data["longitude"] == 77.2090

                # ~1.1 km away with ±15m accuracy -> reliably outside 100m geofence -> 403 Rejected
                outside_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T11:00:00Z",
                        "latitude": "28.6239",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "15.0",
                    },
                    files={"file": ("outside.jpg", b"outside-bytes", "image/jpeg")},
                )
                assert outside_resp.status_code == 403
                detail = outside_resp.json()["detail"]
                assert detail["verification_status"] == "rejected"
                assert detail["error_code"] == "outside_geofence"
                assert detail["distance_meters"] > 100.0
                assert detail["gps_accuracy_meters"] == 15.0
                assert detail["geofence_radius_meters"] == 100.0
                assert detail["verified_at"] is not None

                # Ensure rejected submission did NOT persist DB record or store media
                async with AsyncSessionLocal() as session:
                    rows = (
                        await session.execute(
                            select(Evidence).where(Evidence.project_id == project_id)
                        )
                    ).scalars().all()
                    assert [item.id for item in rows] == [inside_data["id"]]
                stored_files = [p for p in Path(tmp_path).rglob("*") if p.is_file()]
                assert len(stored_files) == 1

                # Manager can still view verified evidence audit record
                verified_only = await client.get(
                    f"/api/projects/{project_id}/evidence",
                    params={"location_verification_status": "verified"},
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert verified_only.status_code == 200
                assert [item["id"] for item in verified_only.json()] == [inside_data["id"]]
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_inaccurate_and_missing_gps_rejected_as_unverified(tmp_path, monkeypatch):
    """Verify denied/missing GPS, missing accuracy, and poor GPS accuracy are rejected."""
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
                project_id, activity_id, _ = await _setup_project_with_location(
                    client, pm_token, eng_id, radius_meters=100.0
                )

                # 1. Missing coordinates (permission denied / GPS unavailable) -> 422 unverified
                missing_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                    },
                    files={"file": ("no_gps.jpg", b"no-gps-bytes", "image/jpeg")},
                )
                assert missing_resp.status_code == 422
                missing_detail = missing_resp.json()["detail"]
                assert missing_detail["verification_status"] == "unverified"
                assert missing_detail["error_code"] == "gps_unavailable"

                # 2. Missing GPS accuracy -> 422 unverified
                no_acc_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:35:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                    },
                    files={"file": ("no_acc.jpg", b"no-acc-bytes", "image/jpeg")},
                )
                assert no_acc_resp.status_code == 422
                assert no_acc_resp.json()["detail"]["verification_status"] == "unverified"
                assert no_acc_resp.json()["detail"]["error_code"] == "gps_accuracy_missing"

                # 3. Poor GPS accuracy exceeding max limit (150m at exact center) -> 422 unverified
                poor_acc_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:40:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "150.0",
                    },
                    files={"file": ("coarse.jpg", b"coarse-bytes", "image/jpeg")},
                )
                assert poor_acc_resp.status_code == 422
                poor_detail = poor_acc_resp.json()["detail"]
                assert poor_detail["verification_status"] == "unverified"
                assert poor_detail["error_code"] == "gps_accuracy_insufficient"
                assert poor_detail["gps_accuracy_meters"] == 150.0

                # 4. Near geofence boundary (~83m away) with ±35m accuracy (83+35 > 100) -> unverified
                uncertain_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:42:00Z",
                        "latitude": "28.61465",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "35.0",
                    },
                    files={"file": ("edge.jpg", b"edge-bytes", "image/jpeg")},
                )
                assert uncertain_resp.status_code == 422
                assert uncertain_resp.json()["detail"]["verification_status"] == "unverified"
                assert uncertain_resp.json()["detail"]["error_code"] == "gps_accuracy_insufficient"

                # 5. Out-of-range coordinates -> 422 unverified
                invalid_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:45:00Z",
                        "latitude": "95.0",
                        "longitude": "200.0",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("bad_gps.jpg", b"bad-gps-bytes", "image/jpeg")},
                )
                assert invalid_resp.status_code == 422
                assert invalid_resp.json()["detail"]["verification_status"] == "unverified"
                assert invalid_resp.json()["detail"]["error_code"] == "invalid_coordinates"

                # No media files stored for any unverified upload
                assert [p for p in Path(tmp_path).rglob("*") if p.is_file()] == []
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_manager_configures_site_location_and_engineer_cannot(tmp_path, monkeypatch):
    """Verify unconfigured sites block upload until owning manager sets coordinates."""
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
                project_id, activity_id, _ = await _setup_project_with_location(
                    client, pm_token, eng_id, site_lat=None, site_lon=None
                )

                # Upload blocked when site location is not configured yet
                unconf_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T11:30:00Z",
                        "latitude": "19.0760",
                        "longitude": "72.8777",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("early.jpg", b"early-bytes", "image/jpeg")},
                )
                assert unconf_resp.status_code == 400
                assert unconf_resp.json()["detail"]["error_code"] == "site_location_not_configured"

                # Invalid site coordinates rejected with 422
                bad_site = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"site_latitude": 91.0, "site_longitude": 77.2},
                )
                assert bad_site.status_code == 422

                # Engineer and non-owner manager cannot modify site coordinates
                assert (
                    await client.patch(
                        f"/api/projects/{project_id}/location",
                        headers={"Authorization": f"Bearer {eng_token}"},
                        json={"site_latitude": 19.0760, "site_longitude": 72.8777},
                    )
                ).status_code == 403
                assert (
                    await client.patch(
                        f"/api/projects/{project_id}/location",
                        headers={"Authorization": f"Bearer {other_pm_token}"},
                        json={"site_latitude": 19.0760, "site_longitude": 72.8777},
                    )
                ).status_code == 403

                # Owner manager sets site address, coordinates, and geofence radius
                ok_patch = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "location": "Bandra Kurla Complex, Mumbai",
                        "site_latitude": 19.0760,
                        "site_longitude": 72.8777,
                        "geofence_radius_meters": 150.0,
                    },
                )
                assert ok_patch.status_code == 200
                updated = ok_patch.json()
                assert updated["location"] == "Bandra Kurla Complex, Mumbai"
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
                        "gps_accuracy_meters": "12.0",
                    },
                    files={"file": ("mumbai.jpg", b"mumbai-bytes", "image/jpeg")},
                )
                assert ev_resp.status_code == 201
                ev_data = ev_resp.json()
                assert ev_data["location_verification_status"] == "verified"
                assert ev_data["gps_accuracy_meters"] == 12.0
                assert ev_data["verified_at"] is not None
        finally:
            await _cleanup_users(pm, other_pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_geofence_regression_ten_km_missing_stale_poor_accuracy_and_invalid(
    tmp_path, monkeypatch
):
    """Cover 10 km away, within-geofence, missing/stale, poor accuracy, invalid coords, and radius shrink."""
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_reg_{suffix}"
    eng = f"eng_reg_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id, _ = await _setup_project_with_location(
                    client,
                    pm_token,
                    eng_id,
                    site_lat=22.686795,
                    site_lon=75.882273,
                    radius_meters=500.0,
                )

                now_iso = datetime.now(timezone.utc).isoformat()
                stale_iso = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()

                # 1. Within-geofence coordinates (~15m away, ±35m accuracy) -> verified
                ok_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                        "latitude": "22.686900",
                        "longitude": "75.882300",
                        "gps_accuracy_meters": "35.0",
                        "gps_captured_at": now_iso,
                    },
                    files={"file": ("inside.jpg", b"inside-bytes", "image/jpeg")},
                )
                assert ok_resp.status_code == 201, ok_resp.text
                ok_id = ok_resp.json()["id"]
                assert ok_resp.json()["location_verification_status"] == "verified"

                # 2. Coordinates ~10 km away with ±35m accuracy -> strictly rejected (403)
                far_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                        "latitude": "22.776700",
                        "longitude": "75.882273",
                        "gps_accuracy_meters": "35.0",
                        "gps_captured_at": now_iso,
                    },
                    files={"file": ("far.jpg", b"far-bytes", "image/jpeg")},
                )
                assert far_resp.status_code == 403
                assert far_resp.json()["detail"]["verification_status"] == "rejected"
                assert far_resp.json()["detail"]["distance_meters"] > 9000

                # 3. Missing coordinates & stale GPS fix -> unverified (422)
                missing_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                    },
                    files={"file": ("missing.jpg", b"missing-bytes", "image/jpeg")},
                )
                assert missing_resp.status_code == 422
                assert missing_resp.json()["detail"]["error_code"] == "gps_unavailable"

                stale_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                        "latitude": "22.686900",
                        "longitude": "75.882300",
                        "gps_accuracy_meters": "15.0",
                        "gps_captured_at": stale_iso,
                    },
                    files={"file": ("stale.jpg", b"stale-bytes", "image/jpeg")},
                )
                assert stale_resp.status_code == 422
                assert stale_resp.json()["detail"]["error_code"] == "gps_stale"

                # 4. Poor GPS accuracy -> unverified (422)
                poor_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                        "latitude": "22.686795",
                        "longitude": "75.882273",
                        "gps_accuracy_meters": "550.0",
                        "gps_captured_at": now_iso,
                    },
                    files={"file": ("poor.jpg", b"poor-bytes", "image/jpeg")},
                )
                assert poor_resp.status_code == 422
                assert poor_resp.json()["detail"]["error_code"] == "gps_accuracy_insufficient"

                # 5. Invalid coordinates -> unverified (422)
                invalid_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": now_iso,
                        "latitude": "123.45",
                        "longitude": "75.882273",
                        "gps_accuracy_meters": "15.0",
                    },
                    files={"file": ("invalid.jpg", b"invalid-bytes", "image/jpeg")},
                )
                assert invalid_resp.status_code == 422
                assert invalid_resp.json()["detail"]["error_code"] == "invalid_coordinates"

                # Moving site pin far away re-evaluates previously verified evidence as rejected
                move_resp = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "site_latitude": 22.776700,
                        "site_longitude": 75.882273,
                        "geofence_radius_meters": 200.0,
                    },
                )
                assert move_resp.status_code == 200
                async with AsyncSessionLocal() as session:
                    ev_row = (
                        await session.execute(select(Evidence).where(Evidence.id == ok_id))
                    ).scalar_one()
                    assert ev_row.location_verification_status == "rejected"
                    assert ev_row.distance_meters > 9000
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())
