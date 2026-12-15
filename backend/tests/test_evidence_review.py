import asyncio
import uuid

import httpx
from sqlalchemy import delete

from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.analysis_result import AnalysisResult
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
    password = "Password123!"
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "role": role,
        },
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    return reg.json()["id"], login.json()["access_token"]


async def _upload_sample_photo(
    client: httpx.AsyncClient,
    token: str,
    project_id: int,
    activity_id: int,
) -> int:
    resp = await client.post(
        f"/api/projects/{project_id}/evidence",
        headers={"Authorization": f"Bearer {token}"},
        data={
            "activity_id": str(activity_id),
            "captured_at": "2026-04-10T09:00:00Z",
            "latitude": "19.0760",
            "longitude": "72.8777",
            "gps_accuracy_meters": "12.0",
        },
        files={
            "file": ("site_photo.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00", "image/jpeg"),
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["review_status"] == "pending"
    assert body["review_notes"] is None
    assert body["reviewed_at"] is None
    return body["id"]


def test_evidence_review_lifecycle_advisory_reassignment_and_permissions() -> None:
    suffix = _unique_suffix()
    pm1_name = f"rev_pm1_{suffix}"
    pm2_name = f"rev_pm2_{suffix}"
    eng1_name = f"rev_eng1_{suffix}"
    eng2_name = f"rev_eng2_{suffix}"

    async def scenario() -> None:
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                pm1_id, pm1_tok = await _register_and_login(client, pm1_name, "project_manager")
                _, pm2_tok = await _register_and_login(client, pm2_name, "project_manager")
                eng1_id, eng1_tok = await _register_and_login(client, eng1_name, "site_engineer")
                eng2_id, eng2_tok = await _register_and_login(client, eng2_name, "site_engineer")

                proj_a = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": "Review Tower A",
                            "site_latitude": 19.0760,
                            "site_longitude": 72.8777,
                            "geofence_radius_meters": 200.0,
                            "planned_start_date": "2026-01-01",
                            "planned_end_date": "2026-06-30",
                        },
                    )
                ).json()["id"]

                proj_b = (
                    await client.post(
                        "/api/projects",
                        headers={"Authorization": f"Bearer {pm2_tok}"},
                        json={
                            "name": "Other Project B",
                            "planned_start_date": "2026-01-01",
                            "planned_end_date": "2026-06-30",
                        },
                    )
                ).json()["id"]

                for eid in (eng1_id, eng2_id):
                    assign = await client.post(
                        f"/api/projects/{proj_a}/assignments",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"engineer_id": eid},
                    )
                    assert assign.status_code == 201

                act_foundations = (
                    await client.post(
                        f"/api/projects/{proj_a}/activities",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": "Excavation and Foundations",
                            "planned_start_date": "2026-01-05",
                            "planned_end_date": "2026-02-15",
                            "progress": 10.0,
                            "status": "in_progress",
                        },
                    )
                ).json()["id"]

                act_plaster = (
                    await client.post(
                        f"/api/projects/{proj_a}/activities",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": "Interior Plastering",
                            "planned_start_date": "2026-03-01",
                            "planned_end_date": "2026-04-15",
                            "progress": 0.0,
                            "status": "not_started",
                        },
                    )
                ).json()["id"]

                act_b = (
                    await client.post(
                        f"/api/projects/{proj_b}/activities",
                        headers={"Authorization": f"Bearer {pm2_tok}"},
                        json={
                            "name": "Cross Project Activity",
                            "planned_start_date": "2026-01-05",
                            "planned_end_date": "2026-02-15",
                            "progress": 0.0,
                            "status": "not_started",
                        },
                    )
                ).json()["id"]

                ev_id = await _upload_sample_photo(client, eng1_tok, proj_a, act_foundations)

                # Attach an advisory AI analysis showing plastering on foundations activity
                async with AsyncSessionLocal() as session:
                    session.add(
                        AnalysisResult(
                            project_id=proj_a,
                            activity_id=act_foundations,
                            analysis_type="vision_construction_progress",
                            result={
                                "evidence_id": ev_id,
                                "observed_stage": "finishing_plaster",
                                "detected_components": [{"component": "plastering"}],
                                "overall_confidence": 0.88,
                            },
                            confidence=0.88,
                            model_version="gemini:gemini-3.5-flash-lite",
                        )
                    )
                    await session.commit()

                # Unauthorized role/owner checks on review & reassign
                for tok in (eng1_tok, pm2_tok):
                    r_rev = await client.post(
                        f"/api/projects/{proj_a}/evidence/{ev_id}/review",
                        headers={"Authorization": f"Bearer {tok}"},
                        json={"review_status": "approved", "review_notes": "Attempt"},
                    )
                    assert r_rev.status_code == 403
                    r_reas = await client.post(
                        f"/api/projects/{proj_a}/evidence/{ev_id}/reassign-activity",
                        headers={"Authorization": f"Bearer {tok}"},
                        json={"activity_id": act_plaster, "notes": "Attempt"},
                    )
                    assert r_reas.status_code == 403

                # Assigned teammate eng2 cannot view eng1's review history
                r_eng2_hist = await client.get(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/reviews",
                    headers={"Authorization": f"Bearer {eng2_tok}"},
                )
                assert r_eng2_hist.status_code == 403

                # Manager flags with notes; AI mismatch is strictly advisory
                flag_resp = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/review",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "review_status": "flagged",
                        "review_notes": "Looks like plastering rather than excavation.",
                    },
                )
                assert flag_resp.status_code == 200, flag_resp.text
                flag_data = flag_resp.json()
                assert flag_data["evidence"]["review_status"] == "flagged"
                assert flag_data["evidence"]["reviewed_by_id"] == pm1_id
                assert flag_data["ai_advisory"]["mismatch_detected"] is True

                # Manager requests reupload
                reupload_resp = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/review",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "review_status": "reupload_requested",
                        "review_notes": "Please retake wide-angle shot.",
                    },
                )
                assert reupload_resp.status_code == 200
                assert reupload_resp.json()["evidence"]["review_status"] == "reupload_requested"

                # Manager cannot reassign to cross-project activity (404) or same activity (400)
                cross_reas = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/reassign-activity",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={"activity_id": act_b},
                )
                assert cross_reas.status_code == 404

                same_reas = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/reassign-activity",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={"activity_id": act_foundations},
                )
                assert same_reas.status_code == 400

                # Manager reassigns to Interior Plastering in same project -> advisory clears & audit updates
                reas_resp = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/reassign-activity",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "activity_id": act_plaster,
                        "notes": "Reassigned to Interior Plastering after verification.",
                    },
                )
                assert reas_resp.status_code == 200, reas_resp.text
                reas_data = reas_resp.json()
                assert reas_data["evidence"]["activity_id"] == act_plaster
                assert reas_data["event"]["action_type"] == "reassign_activity"
                assert reas_data["event"]["previous_activity_id"] == act_foundations
                assert reas_data["event"]["new_activity_id"] == act_plaster
                assert reas_data["ai_advisory"]["mismatch_detected"] is False

                # Manager approves even regardless of previous advisory
                app_resp = await client.post(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/review",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={"review_status": "approved", "review_notes": "Verified on correct activity."},
                )
                assert app_resp.status_code == 200
                assert app_resp.json()["evidence"]["review_status"] == "approved"

                # Filter list by review_status works
                filtered = await client.get(
                    f"/api/projects/{proj_a}/evidence?review_status=approved",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                )
                assert filtered.status_code == 200
                assert [item["id"] for item in filtered.json()] == [ev_id]

                # Uploading engineer can view review feedback & audit history (with ai_advisory=None)
                eng_hist = await client.get(
                    f"/api/projects/{proj_a}/evidence/{ev_id}/reviews",
                    headers={"Authorization": f"Bearer {eng1_tok}"},
                )
                assert eng_hist.status_code == 200, eng_hist.text
                hist_body = eng_hist.json()
                assert hist_body["ai_advisory"] is None
                assert hist_body["evidence"]["review_status"] == "approved"
                assert hist_body["evidence"]["review_notes"] == "Verified on correct activity."
                assert [e["action_type"] for e in hist_body["history"]] == [
                    "review",
                    "review",
                    "reassign_activity",
                    "review",
                ]
        finally:
            await _cleanup_users(pm1_name, pm2_name, eng1_name, eng2_name)
            await engine.dispose()

    asyncio.run(scenario())
