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


def test_activity_duration_and_planned_vs_actual_comparison_workflow():
    """Verify activity duration_days derivation, planned vs actual comparison, and permissions."""
    from app.models.progress_record import ProgressRecord

    suffix = _unique_suffix()
    pm1 = f"pm_cmp1_{suffix}"
    pm2 = f"pm_cmp2_{suffix}"
    eng = f"eng_cmp_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm1_tok = await _register_and_login(client, pm1, "project_manager")
                _, pm2_tok = await _register_and_login(client, pm2, "project_manager")
                eng_id, eng_tok = await _register_and_login(client, eng, "site_engineer")
                project_id = await _create_project(client, pm1_tok, "Comparison Project")

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/assignments",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                # Create activity using start date + duration_days (10 inclusive days -> May 10)
                act1_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "name": "Site Excavation",
                        "planned_start_date": "2026-05-01",
                        "duration_days": 10,
                        "progress": 100.0,
                        "status": "completed",
                    },
                )
                assert act1_resp.status_code == 201, act1_resp.text
                act1 = act1_resp.json()
                assert act1["planned_end_date"] == "2026-05-10"
                assert act1["duration_days"] == 10

                # Update activity duration_days -> recalculates planned_end_date
                upd_resp = await client.patch(
                    f"/api/projects/{project_id}/activities/{act1['id']}",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={"duration_days": 12},
                )
                assert upd_resp.status_code == 200
                assert upd_resp.json()["planned_end_date"] == "2026-05-12"
                assert upd_resp.json()["duration_days"] == 12

                # Create delayed activity and AI-tracked activity
                act2_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "name": "Column Reinforcement",
                        "planned_start_date": "2026-05-01",
                        "planned_end_date": "2026-05-10",
                        "progress": 20.0,
                        "status": "in_progress",
                    },
                )
                assert act2_resp.status_code == 201
                act2 = act2_resp.json()

                act3_resp = await client.post(
                    f"/api/projects/{project_id}/activities",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                    json={
                        "name": "Slab Shuttering",
                        "planned_start_date": "2026-05-11",
                        "planned_end_date": "2026-05-21",
                        "progress": 0.0,
                        "status": "in_progress",
                    },
                )
                assert act3_resp.status_code == 201
                act3 = act3_resp.json()

                # Add one overdue milestone and one completed milestone
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/milestones",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={
                            "name": "Foundation Inspection",
                            "planned_date": "2026-05-12",
                            "status": "completed",
                            "actual_date": "2026-05-12",
                        },
                    )
                ).status_code == 201
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/milestones",
                        headers={"Authorization": f"Bearer {pm1_tok}"},
                        json={"name": "Column Signoff", "planned_date": "2026-05-14"},
                    )
                ).status_code == 201

                # Record AI estimate on act3 (50%) and manual confirmation on act2 (40% overriding 20%)
                async with AsyncSessionLocal() as session:
                    session.add_all(
                        [
                            ProgressRecord(
                                project_id=project_id,
                                activity_id=act3["id"],
                                source="ai_estimate",
                                approval_status="approved",
                                approved_progress_percentage=50.0,
                                progress_percentage=50.0,
                                confidence_score=0.84,
                            ),
                            ProgressRecord(
                                project_id=project_id,
                                activity_id=act2["id"],
                                source="ai_estimate",
                                progress_percentage=25.0,
                                confidence_score=0.72,
                            ),
                            ProgressRecord(
                                project_id=project_id,
                                activity_id=act2["id"],
                                source="manual_confirmation",
                                progress_percentage=40.0,
                            ),
                        ]
                    )
                    await session.commit()

                # Engineer and non-owning manager get 403 on comparison analytics
                for tok in (eng_tok, pm2_tok):
                    deny = await client.get(
                        f"/api/projects/{project_id}/schedule/comparison",
                        headers={"Authorization": f"Bearer {tok}"},
                    )
                    assert deny.status_code == 403

                # Owning manager gets full Planned vs Actual comparison on 2026-05-16
                cmp_resp = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison?evaluation_date=2026-05-16",
                    headers={"Authorization": f"Bearer {pm1_tok}"},
                )
                assert cmp_resp.status_code == 200, cmp_resp.text
                cmp_data = cmp_resp.json()
                assert cmp_data["total_activities"] == 3
                assert cmp_data["completed_activities"] == 1
                assert cmp_data["delayed_activities"] == 1
                assert cmp_data["on_track_activities"] == 1
                assert cmp_data["max_delay_days"] == 6
                assert cmp_data["total_milestones"] == 2
                assert cmp_data["completed_milestones"] == 1
                assert cmp_data["overdue_milestones"] == 1

                by_id = {item["activity_id"]: item for item in cmp_data["activities"]}
                assert by_id[act1["id"]]["comparison_status"] == "completed"
                assert by_id[act2["id"]]["comparison_status"] == "delayed"
                assert by_id[act2["id"]]["variance_days"] == 6
                assert by_id[act2["id"]]["actual_progress"] == 40.0
                assert by_id[act2["id"]]["progress_source"] == "manual_confirmation"
                assert by_id[act2["id"]]["ai_estimated_progress"] == 25.0
                assert by_id[act3["id"]]["comparison_status"] == "on_track"
                assert by_id[act3["id"]]["actual_progress"] == 50.0
                assert by_id[act3["id"]]["progress_source"] == "ai_estimate"
        finally:
            await _cleanup_users(pm1, pm2, eng)
            await engine.dispose()

    asyncio.run(run())


def test_vision_analysis_receives_submitted_schedule_context(tmp_path, monkeypatch):
    """Ensure existing Gemini vision pipeline receives submitted schedule context."""
    from io import BytesIO
    from PIL import Image
    from app.api.routes.analysis import get_analysis_vision_provider
    from app.core.config import settings
    from app.models.progress_record import ProgressRecord
    from app.schemas.vision import VisionAnalysisRequest, VisionObservationPayload, VisionProviderResponse
    from app.services.vision_providers import BaseVisionProvider

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    captured_requests: list[VisionAnalysisRequest] = []

    class SpyScheduleVisionProvider(BaseVisionProvider):
        name = "spy-vision"

        def __init__(self) -> None:
            super().__init__(model_name="spy-vision-model", timeout_seconds=10.0)

        async def analyze_media(self, request: VisionAnalysisRequest) -> VisionProviderResponse:
            captured_requests.append(request)
            obs = VisionObservationPayload(
                scene_description="Reinforced columns partially visible, framing occluded.",
                observed_stage="superstructure",
                components=[
                    {
                        "component_type": "Columns",
                        "assessable": False,
                        "visual_observation": "Single corner angle only.",
                        "confidence": 0.4,
                        "evidence_refs": [request.frames[0].frame_ref],
                        "visibility_limitations": ["Partial framing"],
                    }
                ],
                visibility_limitations=["Partial view"],
                missing_visual_evidence=["Other elevations"],
                overall_confidence=0.4,
            )
            return VisionProviderResponse(
                success=True,
                provider_name=self.name,
                model_name=self.model_name,
                observation=obs,
                raw_text="{}",
            )

    suffix = _unique_suffix()
    pm = f"pm_vis_{suffix}"
    eng = f"eng_vis_{suffix}"

    async def run():
        app.dependency_overrides[get_analysis_vision_provider] = lambda: SpyScheduleVisionProvider()
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                _, pm_tok = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_tok = await _register_and_login(client, eng, "site_engineer")

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "name": "Schedule Vision Tower",
                        "site_latitude": 19.0760,
                        "site_longitude": 72.8777,
                        "geofence_radius_meters": 200.0,
                        "planned_start_date": "2026-05-01",
                        "planned_end_date": "2026-08-01",
                    },
                )
                project_id = proj_resp.json()["id"]
                await client.post(
                    f"/api/projects/{project_id}/assignments",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"engineer_id": eng_id},
                )
                act = (
                    await client.post(
                        f"/api/projects/{project_id}/activities",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "name": "Ground Floor Columns",
                            "planned_start_date": "2026-05-02",
                            "duration_days": 14,
                        },
                    )
                ).json()
                await client.post(
                    f"/api/projects/{project_id}/milestones",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"name": "Superstructure Frame", "planned_date": "2026-05-20"},
                )

                buf = BytesIO()
                Image.new("RGB", (64, 64), color=(120, 120, 120)).save(buf, format="JPEG")
                ev = (
                    await client.post(
                        f"/api/projects/{project_id}/evidence",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                        data={
                            "activity_id": str(act["id"]),
                            "captured_at": "2026-05-10T10:00:00Z",
                            "latitude": "19.0760",
                            "longitude": "72.8777",
                            "gps_accuracy_meters": "10.0",
                        },
                        files={"file": ("col.jpg", buf.getvalue(), "image/jpeg")},
                    )
                ).json()

                an_resp = await client.post(
                    f"/api/projects/{project_id}/evidence/{ev['id']}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_tok}"},
                )
                assert an_resp.status_code == 201, an_resp.text
                assert an_resp.json()["status"] == "completed"
                assert len(captured_requests) == 1
                ctx = captured_requests[0].schedule_context or ""
                assert "Ground Floor Columns" in ctx
                assert "14d" in ctx
                assert "Superstructure Frame" in ctx
                # Insufficient evidence must NOT invent a progress record
                async with AsyncSessionLocal() as session:
                    from sqlalchemy import select
                    recs = (
                        await session.execute(
                            select(ProgressRecord).where(ProgressRecord.project_id == project_id)
                        )
                    ).scalars().all()
                    assert recs == []
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def test_schedule_versioning_and_baseline_protection():
    """Verify immutable schedule versions, baseline protection, version diffing, and report version linkage."""
    suffix = _unique_suffix()
    pm = f"pm_ver_{suffix}"
    eng = f"eng_ver_{suffix}"

    csv_v1 = (
        "name,planned_start_date,planned_end_date,status\n"
        "Excavation,2026-05-01,2026-05-10,not_started\n"
        "Foundation PCC,2026-05-11,2026-05-20,not_started\n"
    ).encode("utf-8")
    csv_v2 = (
        "name,planned_start_date,planned_end_date,status\n"
        "Excavation,2026-05-01,2026-05-12,in_progress\n"
        "Columns Ground Floor,2026-05-13,2026-05-25,not_started\n"
    ).encode("utf-8")

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                pm_id, pm_tok = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_tok = await _register_and_login(client, eng, "site_engineer")
                project_id = await _create_project(client, pm_tok, "Versioned Tower")

                assert (
                    await client.post(
                        f"/api/projects/{project_id}/assignments",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                # 1. Upload v1 CSV (pending approval; does not drive baseline)
                up_v1 = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("sched_v1.csv", csv_v1, "text/csv")},
                )
                assert up_v1.status_code == 201, up_v1.text
                v1 = up_v1.json()
                assert v1["version_number"] == 1
                assert v1["status"] == "extracted"
                assert v1["is_current_baseline"] is False

                cmp_unapproved = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison?evaluation_date=2026-05-15",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                )
                assert cmp_unapproved.status_code == 200
                assert cmp_unapproved.json()["baseline_approved"] is False
                assert cmp_unapproved.json()["current_baseline_version"] is None

                # 2. Approve v1 -> becomes immutable active baseline
                apv_v1 = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{v1['id']}/approve",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "activities": v1["extracted_payload"]["activities"],
                        "milestones": [],
                        "replace_existing_baseline": True,
                    },
                )
                assert apv_v1.status_code == 200, apv_v1.text
                v1_apv = apv_v1.json()
                assert v1_apv["version_number"] == 1
                assert v1_apv["status"] == "approved"
                assert v1_apv["is_current_baseline"] is True
                assert v1_apv["approved_by_id"] == pm_id
                assert v1_apv["approved_at"] is not None

                # Approved v1 cannot be edited, re-approved, or rejected
                assert (
                    await client.patch(
                        f"/api/projects/{project_id}/schedule/uploads/{v1['id']}",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                        json={
                            "activities": v1["extracted_payload"]["activities"],
                            "milestones": [],
                        },
                    )
                ).status_code == 400
                assert (
                    await client.post(
                        f"/api/projects/{project_id}/schedule/uploads/{v1['id']}/reject",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).status_code == 400

                # 3. Record progress & delay under v1 -> linked to v1.id
                acts_v1 = (
                    await client.get(
                        f"/api/projects/{project_id}/activities",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                excav_id = next(a["id"] for a in acts_v1 if a["name"] == "Excavation")

                pr_v1 = await client.post(
                    f"/api/projects/{project_id}/activities/{excav_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"progress_percentage": 100.0, "notes": "Done under v1"},
                )
                assert pr_v1.status_code == 201
                assert pr_v1.json()["schedule_version_id"] == v1["id"]

                dl_v1 = await client.post(
                    f"/api/projects/{project_id}/activities/{excav_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"evaluation_date": "2026-05-15"},
                )
                assert dl_v1.status_code in (200, 201)
                assert dl_v1.json()["schedule_version_id"] == v1["id"]

                # 4. Upload revised v2 CSV -> creates version 2 without overwriting v1 baseline
                up_v2 = await client.post(
                    f"/api/projects/{project_id}/schedule/upload",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    files={"file": ("sched_v2.csv", csv_v2, "text/csv")},
                )
                assert up_v2.status_code == 201, up_v2.text
                v2 = up_v2.json()
                assert v2["version_number"] == 2
                assert v2["status"] == "extracted"
                assert v2["is_current_baseline"] is False

                cmp_while_v2_pending = await client.get(
                    f"/api/projects/{project_id}/schedule/comparison?evaluation_date=2026-05-15",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                )
                assert cmp_while_v2_pending.status_code == 200
                cmp_pending_json = cmp_while_v2_pending.json()
                assert cmp_pending_json["current_baseline_version"]["id"] == v1["id"]
                assert [a["name"] for a in cmp_pending_json["activities"]] == [
                    "Excavation",
                    "Foundation PCC",
                ]

                # 5. Approve v2 -> v2 becomes active baseline; v1 preserved & marked superseded
                apv_v2 = await client.post(
                    f"/api/projects/{project_id}/schedule/uploads/{v2['id']}/approve",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={
                        "activities": v2["extracted_payload"]["activities"],
                        "milestones": [],
                        "replace_existing_baseline": True,
                    },
                )
                assert apv_v2.status_code == 200, apv_v2.text
                v2_apv = apv_v2.json()
                assert v2_apv["is_current_baseline"] is True
                assert v2_apv["version_number"] == 2

                # Check v1 remains immutable and linked to historical reports
                v1_hist = (
                    await client.get(
                        f"/api/projects/{project_id}/schedule/versions/{v1['id']}",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                assert v1_hist["status"] == "approved"
                assert v1_hist["is_current_baseline"] is False
                assert v1_hist["superseded_at"] is not None
                assert len(v1_hist["approved_payload"]["activities"]) == 2

                # New delay assessment links to v2, while historical v1 record keeps v1.id
                dl_v2 = await client.post(
                    f"/api/projects/{project_id}/activities/{excav_id}/delay-assessment",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    json={"evaluation_date": "2026-05-16"},
                )
                assert dl_v2.status_code in (200, 201)
                assert dl_v2.json()["schedule_version_id"] == v2["id"]

                all_delays = (
                    await client.get(
                        f"/api/projects/{project_id}/delay-assessments",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                assert all_delays[0]["schedule_version_id"] == v1["id"]
                assert all_delays[-1]["schedule_version_id"] == v2["id"]

                # New comparison uses ONLY currently approved v2 baseline
                cmp_v2 = (
                    await client.get(
                        f"/api/projects/{project_id}/schedule/comparison?evaluation_date=2026-05-16",
                        headers={"Authorization": f"Bearer {pm_tok}"},
                    )
                ).json()
                assert cmp_v2["current_baseline_version"]["id"] == v2["id"]
                assert sorted(a["name"] for a in cmp_v2["activities"]) == [
                    "Columns Ground Floor",
                    "Excavation",
                ]

                # 6. Compare v1 vs v2 & enforce manager-only RBAC
                assert (
                    await client.get(
                        f"/api/projects/{project_id}/schedule/versions/compare",
                        headers={"Authorization": f"Bearer {eng_tok}"},
                        params={"base_version_id": v1["id"], "target_version_id": v2["id"]},
                    )
                ).status_code == 403

                diff_resp = await client.get(
                    f"/api/projects/{project_id}/schedule/versions/compare",
                    headers={"Authorization": f"Bearer {pm_tok}"},
                    params={"base_version_id": v1["id"], "target_version_id": v2["id"]},
                )
                assert diff_resp.status_code == 200, diff_resp.text
                diff = diff_resp.json()
                assert diff["added_activities"] == 1
                assert diff["removed_activities"] == 1
                assert diff["modified_activities"] == 1
                assert diff["unchanged_activities"] == 0
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())
