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


async def _setup_project_and_activity(
    client: httpx.AsyncClient,
    pm_token: str,
    eng_id: int | None = None,
) -> tuple[int, int]:
    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": f"Site Project {_unique_suffix()}",
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-12-31",
            "site_latitude": 28.6139,
            "site_longitude": 77.2090,
            "geofence_radius_meters": 200.0,
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    if eng_id is not None:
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
            "name": "Column Concreting",
            "planned_start_date": "2026-02-01",
            "planned_end_date": "2026-02-15",
        },
    )
    assert act_resp.status_code == 201
    return project_id, act_resp.json()["id"]


def test_photo_and_video_upload_listing_and_download(tmp_path, monkeypatch):
    """Verify photo/video upload, metadata persistence, listing, and authenticated download."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"pm_ev_{suffix}"
    eng = f"eng_ev_{suffix}"
    photo_bytes = b"\xff\xd8\xff\xe0fake-jpeg-content"
    video_bytes = b"\x00\x00\x00\x18ftypmp42fake-mp4-content"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id = await _setup_project_and_activity(
                    client, pm_token, eng_id
                )

                photo_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "12.0",
                    },
                    files={"file": ("../../site_photo.jpg", photo_bytes, "image/jpeg")},
                )
                assert photo_resp.status_code == 201
                photo_data = photo_resp.json()
                assert photo_data["project_id"] == project_id
                assert photo_data["activity_id"] == activity_id
                assert photo_data["uploaded_by_id"] == eng_id
                assert photo_data["original_filename"] == "site_photo.jpg"
                assert photo_data["media_type"] == "photo"
                assert photo_data["mime_type"] == "image/jpeg"
                assert photo_data["file_size"] == len(photo_bytes)
                assert photo_data["latitude"] == 28.6139
                assert photo_data["longitude"] == 77.2090
                assert photo_data["gps_accuracy_meters"] == 12.0
                assert photo_data["location_verification_status"] == "verified"
                assert photo_data["verified_at"] is not None
                assert "file_path" not in photo_data

                video_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T11:00:00Z",
                        "latitude": "28.6140",
                        "longitude": "77.2091",
                        "gps_accuracy_meters": "15.0",
                    },
                    files={"file": ("walkthrough.mp4", video_bytes, "video/mp4")},
                )
                assert video_resp.status_code == 201
                video_data = video_resp.json()
                assert video_data["media_type"] == "video"
                assert video_data["mime_type"] == "video/mp4"
                assert video_data["file_size"] == len(video_bytes)

                # Verify DB persistence and unique UUID-based stored path inside tmp_path
                async with AsyncSessionLocal() as session:
                    db_photo = (
                        await session.execute(
                            select(Evidence).where(Evidence.id == photo_data["id"])
                        )
                    ).scalar_one()
                    assert db_photo.file_path.startswith(f"project_{project_id}/")
                    assert "site_photo.jpg" not in db_photo.file_path
                    stored_full_path = (Path(tmp_path) / db_photo.file_path).resolve()
                    assert stored_full_path.is_file()
                    assert stored_full_path.read_bytes() == photo_bytes

                # Owning manager and assigned engineer can list, view metadata, and download
                for token in (pm_token, eng_token):
                    list_resp = await client.get(
                        f"/api/projects/{project_id}/evidence",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    assert list_resp.status_code == 200
                    assert [item["id"] for item in list_resp.json()] == [
                        photo_data["id"],
                        video_data["id"],
                    ]

                    meta_resp = await client.get(
                        f"/api/projects/{project_id}/evidence/{photo_data['id']}",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    assert meta_resp.status_code == 200
                    assert meta_resp.json()["id"] == photo_data["id"]

                    dl_resp = await client.get(
                        f"/api/projects/{project_id}/evidence/{photo_data['id']}/download",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    assert dl_resp.status_code == 200
                    assert dl_resp.content == photo_bytes

                # Unauthenticated download is rejected
                unauth_dl = await client.get(
                    f"/api/projects/{project_id}/evidence/{photo_data['id']}/download"
                )
                assert unauth_dl.status_code == 401
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_invalid_file_type_size_and_coordinates_rejected(tmp_path, monkeypatch):
    """Verify invalid file types, oversized files, and invalid coordinates are rejected."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "MAX_PHOTO_SIZE_MB", 1)
    suffix = _unique_suffix()
    pm = f"pm_evval_{suffix}"
    eng = f"eng_evval_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                project_id, activity_id = await _setup_project_and_activity(
                    client, pm_token, eng_id
                )

                # Invalid file extension / MIME type
                bad_type = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6",
                        "longitude": "77.2",
                    },
                    files={"file": ("notes.txt", b"plain text", "text/plain")},
                )
                assert bad_type.status_code == 400

                # Extension/MIME mismatch
                mismatch = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6",
                        "longitude": "77.2",
                    },
                    files={"file": ("fake.jpg", b"not-a-jpeg", "text/plain")},
                )
                assert mismatch.status_code == 400

                # Oversized photo (> 1 MB)
                oversized = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(activity_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("huge.jpg", b"a" * (1024 * 1024 + 10), "image/jpeg")},
                )
                assert oversized.status_code == 413

                # Invalid project site coordinates are rejected
                bad_site_coords = await client.patch(
                    f"/api/projects/{project_id}/location",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={"site_latitude": 95.0, "site_longitude": 77.2},
                )
                assert bad_site_coords.status_code == 422

                # No orphan files left behind in tmp_path
                saved_files = [p for p in Path(tmp_path).rglob("*") if p.is_file()]
                assert saved_files == []
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_evidence_permissions_cross_project_and_deletion(tmp_path, monkeypatch):
    """Verify upload authorization, cross-project activity rejection, and deletion rules."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm_1 = f"pm1_evp_{suffix}"
    pm_2 = f"pm2_evp_{suffix}"
    eng_1 = f"eng1_evp_{suffix}"
    eng_2 = f"eng2_evp_{suffix}"
    unassigned_eng = f"eng3_evp_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_token = await _register_and_login(client, pm_1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm_2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng_1, "site_engineer")
                eng2_id, eng2_token = await _register_and_login(client, eng_2, "site_engineer")
                _, un_token = await _register_and_login(client, unassigned_eng, "site_engineer")

                p1_id, p1_act_id = await _setup_project_and_activity(client, pm1_token, eng1_id)
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                        json={"engineer_id": eng2_id},
                    )
                ).status_code == 201

                _, p2_act_id = await _setup_project_and_activity(client, pm2_token, eng1_id)

                # Project manager cannot upload evidence
                pm_upload = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                    data={
                        "activity_id": str(p1_act_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6",
                        "longitude": "77.2",
                    },
                    files={"file": ("pm.jpg", b"img", "image/jpeg")},
                )
                assert pm_upload.status_code == 403

                # Unassigned engineer cannot upload or view evidence
                un_upload = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {un_token}"},
                    data={
                        "activity_id": str(p1_act_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6",
                        "longitude": "77.2",
                    },
                    files={"file": ("un.jpg", b"img", "image/jpeg")},
                )
                assert un_upload.status_code == 403

                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence",
                        headers={"Authorization": f"Bearer {un_token}"},
                    )
                ).status_code == 403

                # Cross-project activity rejection (uploading to P1 with P2's activity_id)
                cross_proj = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(p2_act_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6",
                        "longitude": "77.2",
                    },
                    files={"file": ("cross.jpg", b"img", "image/jpeg")},
                )
                assert cross_proj.status_code == 404

                # Valid upload by eng_1
                ok_upload = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(p1_act_id),
                        "captured_at": "2026-02-05T10:30:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("valid.png", b"png-bytes", "image/png")},
                )
                assert ok_upload.status_code == 201
                evidence_id = ok_upload.json()["id"]

                # Project manager owner and another assigned engineer CANNOT delete evidence
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.delete(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403

                # Other project manager and other assigned engineer cannot view, download, or list P1 evidence
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}/download",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                eng2_list = await client.get(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng2_token}"},
                )
                assert eng2_list.status_code == 200 and eng2_list.json() == []
                pm1_list = await client.get(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert pm1_list.status_code == 200 and [i["id"] for i in pm1_list.json()] == [evidence_id]
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}/download",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # Uploading engineer CAN delete their own submission (and file is removed)
                del_resp = await client.delete(
                    f"/api/projects/{p1_id}/evidence/{evidence_id}",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert del_resp.status_code == 200
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/evidence/{evidence_id}",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 404
                assert [p for p in Path(tmp_path).rglob("*") if p.is_file()] == []
        finally:
            await _cleanup_users(pm_1, pm_2, eng_1, eng_2, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())
