import asyncio
from datetime import datetime, timezone
import io
import uuid

import httpx
from PIL import Image
from sqlalchemy import delete

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.progress_record import ProgressRecord
from app.models.user import User
from app.schemas.progress import ProgressApprovalStatus, ProgressSource


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


def _make_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (120, 140, 160)).save(buf, format="JPEG")
    return buf.getvalue()


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


async def _register_and_login(
    client: httpx.AsyncClient, username: str, role: str
) -> tuple[int, str]:
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPassword123!",
            "role": role,
        },
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/auth/login",
        json={"email": f"{username}@example.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return me.json()["id"], token


def test_in_app_notifications_triggers_recipients_and_read_state(tmp_path, monkeypatch):
    """Verify end-to-end notification triggers, recipient isolation, and read/unread APIs."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"npm_{suffix}"
    eng1 = f"neng1_{suffix}"
    eng2 = f"neng2_{suffix}"

    async def scenario():
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                # 1. Unauthenticated access rejected
                assert (await client.get("/api/notifications")).status_code == 401
                assert (await client.get("/api/notifications/unread-count")).status_code == 401
                assert (await client.patch("/api/notifications/1/read")).status_code == 401
                assert (await client.post("/api/notifications/mark-all-read")).status_code == 401

                _, pm_tok = await _register_and_login(client, pm, "project_manager")
                eng1_id, eng1_tok = await _register_and_login(client, eng1, "site_engineer")
                _, eng2_tok = await _register_and_login(client, eng2, "site_engineer")

                # 2. Create project and assign eng1 (eng2 stays unassigned)
                proj = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "name": f"Notif Tower {suffix}",
                            "location": "Indore",
                            "planned_start_date": "2026-10-01",
                            "planned_end_date": "2026-12-31",
                            "site_latitude": 22.75,
                            "site_longitude": 75.89,
                            "geofence_radius_meters": 200.0,
                        },
                    )
                ).json()
                project_id = proj["id"]

                assign_resp = await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"engineer_id": eng1_id},
                )
                assert assign_resp.status_code == 201

                # 3. Schedule updates (activity create/update + milestone create) -> eng1
                act1 = (
                    await client.post(
                        f"/api/projects/{project_id}/activities",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "name": "Foundation Pour",
                            "planned_start_date": "2026-10-05",
                            "planned_end_date": "2026-10-15",
                            "progress": 0.0,
                            "status": "not_started",
                        },
                    )
                ).json()
                act2 = (
                    await client.post(
                        f"/api/projects/{project_id}/activities",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "name": "Columns Casting",
                            "planned_start_date": "2026-10-16",
                            "planned_end_date": "2026-10-30",
                            "progress": 0.0,
                            "status": "not_started",
                        },
                    )
                ).json()
                assert (
                    await client.patch(
                        f"/api/projects/{project_id}/activities/{act1['id']}",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"planned_end_date": "2026-10-18"},
                    )
                ).status_code == 200
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/milestones",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "name": "Plinth Complete",
                            "planned_date": "2026-10-20",
                            "status": "pending",
                        },
                    )
                ).status_code == 201

                # Baseline approval via CSV upload -> eng1
                csv_bytes = (
                    "type,name,planned_start_date,planned_end_date,planned_date\n"
                    "activity,Foundation Pour,2026-10-05,2026-10-18,\n"
                    "activity,Columns Casting,2026-10-16,2026-10-30,\n"
                    "milestone,Plinth Complete,,,2026-10-20\n"
                ).encode("utf-8")
                up_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("baseline.csv", csv_bytes, "text/csv")},
                )
                assert up_resp.status_code == 201, up_resp.text
                up_body = up_resp.json()
                app_resp = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{up_body['id']}/approve",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "activities": up_body["extracted_payload"]["activities"],
                        "milestones": up_body["extracted_payload"]["milestones"],
                        "replace_existing_baseline": False,
                    },
                )
                assert app_resp.status_code == 200, app_resp.text

                # 4. Evidence upload -> PM
                ev_resp = await client.post(
                    f"/api/projects/{project_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_tok}"},
                    data={
                        "activity_id": str(act1["id"]),
                        "captured_at": datetime.now(timezone.utc).isoformat(),
                        "latitude": "22.75",
                        "longitude": "75.89",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("pour.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev_resp.status_code == 201, ev_resp.text
                ev_id = ev_resp.json()["id"]

                # 5. Evidence review: reupload_requested, approved, flagged, reassigned -> eng1
                for st, note in (
                    ("reupload_requested", "Blurry corner"),
                    ("approved", "Looks clear"),
                    ("flagged", "Check rebar"),
                ):
                    r = await client.post(
                        f"/api/projects/{project_id}/evidence/{ev_id}/review",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"review_status": st, "review_notes": note},
                    )
                    assert r.status_code == 200, r.text

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/evidence/{ev_id}/reassign-activity",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"activity_id": act2["id"], "notes": "Belongs to columns"},
                    )
                ).status_code == 200

                # 6. Progress confirm & AI estimate review -> eng1
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{act1['id']}/progress/confirm",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"progress_percentage": 45.0, "notes": "Site check"},
                    )
                ).status_code == 201

                async with AsyncSessionLocal() as session:
                    ai_rec = ProgressRecord(
                        project_id=project_id,
                        activity_id=act1["id"],
                        evidence_id=ev_id,
                        analysis_job_id=None,
                        recorded_by_id=None,
                        source=ProgressSource.AI_ESTIMATE.value,
                        approval_status=ProgressApprovalStatus.PENDING_APPROVAL.value,
                        progress_percentage=55.0,
                        confidence_score=0.82,
                    )
                    session.add(ai_rec)
                    await session.commit()
                    await session.refresh(ai_rec)
                    ai_rec_id = ai_rec.id

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/activities/{act1['id']}/progress/{ai_rec_id}/review",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"decision": "rejected", "notes": "Low visibility"},
                    )
                ).status_code == 200

                # Verify recipient isolation and exact event coverage
                pm_list = (
                    await client.get(
                        "/api/notifications", headers={"Authorization": f"Bearer {pm_tok}"}
                    )
                ).json()
                assert [n["event_type"] for n in pm_list["items"]] == ["evidence_uploaded"]
                assert pm_list["unread_count"] == 1
                assert pm_list["items"][0]["link_path"] == f"/app/evidence?projectId={project_id}"

                eng1_list = (
                    await client.get(
                        "/api/notifications?limit=50",
                        headers={"Authorization": f"Bearer {eng1_tok}"},
                    )
                ).json()
                eng1_events = {n["event_type"] for n in eng1_list["items"]}
                assert {
                    "project_assigned",
                    "schedule_updated",
                    "schedule_baseline_approved",
                    "evidence_reupload_requested",
                    "evidence_approved",
                    "evidence_flagged",
                    "evidence_reassigned",
                    "progress_updated",
                    "progress_rejected",
                }.issubset(eng1_events)

                eng2_list = (
                    await client.get(
                        "/api/notifications", headers={"Authorization": f"Bearer {eng2_tok}"}
                    )
                ).json()
                assert eng2_list["total"] == 0
                assert eng2_list["unread_count"] == 0

                # Cross-user mark-read rejected (404)
                pm_notif_id = pm_list["items"][0]["id"]
                assert (
                    await client.patch(
                        f"/api/notifications/{pm_notif_id}/read",
                        headers={"Authorization": f"Bearer {eng1_tok}"},
                    )
                ).status_code == 404

                # Single mark-read & unread-count
                mark_one = await client.patch(
                    f"/api/notifications/{pm_notif_id}/read",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                )
                assert mark_one.status_code == 200
                assert mark_one.json()["is_read"] is True
                assert (
                    await client.get(
                        "/api/notifications/unread-count",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()["unread_count"] == 0

                # Unread filter & mark-all-read for eng1
                unread_before = eng1_list["unread_count"]
                assert unread_before >= 9
                unread_only = (
                    await client.get(
                        "/api/notifications?unread_only=true&limit=50",
                        headers={"Authorization": f"Bearer {eng1_tok}"},
                    )
                ).json()
                assert all(not n["is_read"] for n in unread_only["items"])

                mark_all = await client.post(
                    "/api/notifications/mark-all-read",
                    headers={"Authorization": f"Bearer {eng1_tok}"},
                )
                assert mark_all.status_code == 200
                assert mark_all.json()["updated_count"] == unread_before
                assert (
                    await client.get(
                        "/api/notifications/unread-count",
                        headers={"Authorization": f"Bearer {eng1_tok}"},
                    )
                ).json()["unread_count"] == 0
        finally:
            await _cleanup_users(pm, eng1, eng2)
            await engine.dispose()

    asyncio.run(scenario())
