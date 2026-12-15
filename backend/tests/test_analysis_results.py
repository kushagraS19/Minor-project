import asyncio
from datetime import datetime, timezone
import io
from pathlib import Path
import uuid

import httpx
from PIL import Image
import pytest
from sqlalchemy import delete, func, select

from app.api.routes.analysis import get_analysis_vision_provider
from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.analysis_result import AnalysisResult
from app.models.progress_record import ProgressRecord
from app.models.user import User
from app.services import ai_factory
from app.services.ai_providers import DisabledEmbeddingProvider
from app.services.analysis_service import VISION_ANALYSIS_TYPE
from app.services.vision_providers import MockVisionProvider


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


def _make_jpeg_bytes(width: int = 320, height: int = 240) -> bytes:
    img = Image.new("RGB", (width, height), (210, 210, 210))
    for y in range(0, height, 24):
        for x in range(0, width, 24):
            if ((x // 24) + (y // 24)) % 2 == 0:
                for py in range(y, min(y + 24, height)):
                    for px in range(x, min(x + 24, width)):
                        img.putpixel((px, py), (40, 80, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


async def _register_and_login(
    client: httpx.AsyncClient, username: str, role: str
) -> tuple[int, str]:
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": "Password123!",
            "role": role,
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["id"]

    login = await client.post(
        "/api/auth/login",
        json={"email": f"{username}@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    return user_id, login.json()["access_token"]


async def _setup_project_with_activities(
    client: httpx.AsyncClient,
    pm_token: str,
    engineer_id: int,
    name: str,
) -> tuple[int, int, int]:
    proj_resp = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": name,
            "description": "RCC building inspection site",
            "location": "Delhi",
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-12-31",
            "site_latitude": 28.6139,
            "site_longitude": 77.2090,
            "geofence_radius_meters": 500.0,
        },
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    assign_resp = await client.post(
        f"/api/projects/{project_id}/assignments",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={"engineer_id": engineer_id},
    )
    assert assign_resp.status_code == 201

    act1_resp = await client.post(
        f"/api/projects/{project_id}/activities",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": "Superstructure Columns & Slabs",
            "planned_start_date": "2026-02-01",
            "planned_end_date": "2026-03-15",
        },
    )
    assert act1_resp.status_code == 201

    act2_resp = await client.post(
        f"/api/projects/{project_id}/activities",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": "Brickwork & Masonry",
            "planned_start_date": "2026-03-01",
            "planned_end_date": "2026-04-15",
        },
    )
    assert act2_resp.status_code == 201

    return project_id, act1_resp.json()["id"], act2_resp.json()["id"]


def _full_rcc_observation() -> dict:
    return {
        "scene_description": "Multi-component RCC structural frame and masonry progress.",
        "observed_stage": "superstructure",
        "components": [
            {
                "component_type": "Foundations",
                "assessable": True,
                "visual_observation": "Foundation footings cured and finished.",
                "confidence": 0.90,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Columns",
                "assessable": True,
                "visual_observation": "RCC columns poured and cured.",
                "confidence": 0.88,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Beams",
                "assessable": True,
                "visual_observation": "Beam shuttering formwork erected.",
                "confidence": 0.84,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Slabs",
                "assessable": True,
                "visual_observation": "Slab formwork installed.",
                "confidence": 0.82,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Brickwork",
                "assessable": True,
                "visual_observation": "Partial masonry brickwork underway.",
                "confidence": 0.80,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
        ],
        "visibility_limitations": [],
        "missing_visual_evidence": ["Plastering and finishing elevations"],
        "overall_confidence": 0.85,
        "cannot_assess_reason": None,
    }


def test_analysis_results_retrieval_filtering_pagination_and_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify AnalysisResult list/detail retrieval, filters, pagination, diagnostics, and RBAC."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm1 = f"ar_pm1_{suffix}"
    pm2 = f"ar_pm2_{suffix}"
    eng1 = f"ar_eng1_{suffix}"
    eng2 = f"ar_eng2_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory,
            "get_embedding_provider",
            lambda: DisabledEmbeddingProvider(reason="RAG disabled for API test."),
        )
        current_vision: list = [MockVisionProvider(canned_data=_full_rcc_observation())]
        app.dependency_overrides[get_analysis_vision_provider] = lambda: current_vision[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm1_token = await _register_and_login(client, pm1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(
                    client, eng1, "site_engineer"
                )
                _, eng2_token = await _register_and_login(client, eng2, "site_engineer")

                p1_id, a1_id, a2_id = await _setup_project_with_activities(
                    client, pm1_token, eng1_id, f"Result Site 1 {suffix}"
                )
                p2_id, p2_a1_id, _ = await _setup_project_with_activities(
                    client, pm2_token, eng1_id, f"Result Site 2 {suffix}"
                )

                # Upload 2 evidence items in Project 1 (estimated + insufficient_evidence)
                # and 1 evidence item in Project 2.
                ev1_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(a1_id),
                        "captured_at": datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("act1_full.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev1_resp.status_code == 201
                ev1_id = ev1_resp.json()["id"]

                job1_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence/{ev1_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert job1_resp.status_code == 201
                job1_id = job1_resp.json()["id"]

                # Second evidence on Activity 2 -> Insufficient coverage (1 component)
                current_vision[0] = MockVisionProvider()
                ev2_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(a2_id),
                        "captured_at": datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("act2_partial.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev2_resp.status_code == 201
                ev2_id = ev2_resp.json()["id"]

                job2_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence/{ev2_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert job2_resp.status_code == 201
                job2_id = job2_resp.json()["id"]

                # Third evidence in Project 2 (for cross-project isolation tests)
                p2_ev_resp = await client.post(
                    f"/api/projects/{p2_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(p2_a1_id),
                        "captured_at": datetime(2026, 2, 12, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("p2_photo.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert p2_ev_resp.status_code == 201
                p2_ev_id = p2_ev_resp.json()["id"]

                p2_job_resp = await client.post(
                    f"/api/projects/{p2_id}/evidence/{p2_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert p2_job_resp.status_code == 201

                # Record ProgressRecord count before GET calls to prove GET never creates records
                async with AsyncSessionLocal() as session:
                    pr_count_before = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(ProgressRecord.project_id == p1_id)
                        )
                    ).scalar_one()
                    assert pr_count_before == 1

                # 1. Project manager lists all Project 1 results (ordered deterministically)
                pm_list = await client.get(
                    f"/api/projects/{p1_id}/analysis-results",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert pm_list.status_code == 200
                items = pm_list.json()
                assert len(items) == 2
                res1, res2 = items[0], items[1]
                assert res1["project_id"] == p1_id
                assert res1["activity_id"] == a1_id
                assert res1["analysis_job_id"] == job1_id
                assert res1["evidence_id"] == ev1_id
                assert res1["has_aggregation_diagnostics"] is True

                # 9. Successful aggregation diagnostics retrieval (list + detail + sub-endpoint)
                agg1 = res1["progress_aggregation"]
                assert agg1["status"] == "estimated"
                assert agg1["estimated_progress"] is not None
                assert agg1["estimated_progress"] > 0
                assert agg1["effective_coverage_ratio"] == pytest.approx(0.75)
                assert agg1["missing_or_unassessable_weight_ratio"] == pytest.approx(0.25)
                assert agg1["model_confidence"] == pytest.approx(0.85)
                assert agg1["calculation_summary"]
                assert agg1["progress_record_id"] is not None
                assert len(agg1["component_estimates"]) == 7
                foundations_est = next(
                    c
                    for c in agg1["component_estimates"]
                    if c["component_type"] == "Foundations"
                )
                assert foundations_est["assessability_status"] == "observed_and_assessable"
                assert foundations_est["weight"] == pytest.approx(0.15)
                assert foundations_est["effective_weight"] == pytest.approx(0.15)
                assert foundations_est["evidence_refs"] == ["image_001"]

                # 10. Insufficient-evidence diagnostics stay distinct from zero progress
                agg2 = res2["progress_aggregation"]
                assert agg2["status"] == "insufficient_evidence"
                assert agg2["estimated_progress"] is None
                assert agg2["progress_record_id"] is None
                assert len(agg2["insufficiency_reasons"]) >= 1
                assert len(agg2["component_estimates"]) == 7
                cols_est = next(
                    c for c in agg2["component_estimates"] if c["component_type"] == "Columns"
                )
                assert cols_est["assessability_status"] == "observed_and_assessable"
                assert cols_est["estimated_progress"] == pytest.approx(80.0)

                # 2. Individual AnalysisResult retrieval + dedicated progress-aggregation endpoint
                detail_resp = await client.get(
                    f"/api/projects/{p1_id}/analysis-results/{res1['id']}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert detail_resp.status_code == 200
                assert detail_resp.json()["id"] == res1["id"]

                agg_detail_resp = await client.get(
                    f"/api/projects/{p1_id}/analysis-results/{res2['id']}/progress-aggregation",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert agg_detail_resp.status_code == 200
                assert agg_detail_resp.json()["status"] == "insufficient_evidence"
                assert agg_detail_resp.json()["estimated_progress"] is None

                # Verify GET requests did NOT create any ProgressRecord rows
                async with AsyncSessionLocal() as session:
                    pr_count_after = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(ProgressRecord.project_id == p1_id)
                        )
                    ).scalar_one()
                    assert pr_count_after == pr_count_before

                # 3. Activity, evidence, and analysis_job filters
                by_act = await client.get(
                    f"/api/projects/{p1_id}/analysis-results?activity_id={a2_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert by_act.status_code == 200
                assert [item["id"] for item in by_act.json()] == [res2["id"]]

                by_ev = await client.get(
                    f"/api/projects/{p1_id}/analysis-results?evidence_id={ev1_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert by_ev.status_code == 200
                assert [item["id"] for item in by_ev.json()] == [res1["id"]]

                by_job = await client.get(
                    f"/api/projects/{p1_id}/analysis-results?analysis_job_id={job2_id}",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert by_job.status_code == 200
                assert [item["id"] for item in by_job.json()] == [res2["id"]]

                # 13. Pagination (limit & offset)
                page1 = await client.get(
                    f"/api/projects/{p1_id}/analysis-results?limit=1&offset=0",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                page2 = await client.get(
                    f"/api/projects/{p1_id}/analysis-results?limit=1&offset=1",
                    headers={"Authorization": f"Bearer {pm1_token}"},
                )
                assert page1.status_code == 200 and len(page1.json()) == 1
                assert page2.status_code == 200 and len(page2.json()) == 1
                assert page1.json()[0]["id"] == res1["id"]
                assert page2.json()[0]["id"] == res2["id"]

                # 4, 5, 6. Authorization checks
                assert (
                    await client.get(f"/api/projects/{p1_id}/analysis-results")
                ).status_code == 401
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{res1['id']}",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{res1['id']}/progress-aggregation",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{res1['id']}",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{res1['id']}/progress-aggregation",
                        headers={"Authorization": f"Bearer {pm2_token}"},
                    )
                ).status_code == 403

                # 7. Cross-project result isolation -> 404
                p2_list = await client.get(
                    f"/api/projects/{p2_id}/analysis-results",
                    headers={"Authorization": f"Bearer {pm2_token}"},
                )
                assert p2_list.status_code == 200
                p2_res_id = p2_list.json()[0]["id"]

                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{p2_res_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results/{p2_res_id}/progress-aggregation",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404

                # 8. Invalid / cross-project activity and evidence filters -> 404 (or 422 on non-positive ints)
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results?activity_id={p2_a1_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results?evidence_id={p2_ev_id}",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 404
                assert (
                    await client.get(
                        f"/api/projects/{p1_id}/analysis-results?activity_id=0",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 422
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm1, pm2, eng1, eng2)
            await engine.dispose()

    asyncio.run(run())


def test_legacy_and_malformed_analysis_result_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify legacy AnalysisResult records return without fabricated fields and malformed JSON fails safely."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"ar_leg_pm_{suffix}"
    eng = f"ar_leg_eng_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory,
            "get_embedding_provider",
            lambda: DisabledEmbeddingProvider(reason="RAG disabled."),
        )
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, _ = await _register_and_login(client, eng, "site_engineer")
                p_id, a_id, _ = await _setup_project_with_activities(
                    client, pm_token, eng_id, f"Legacy & Malformed Site {suffix}"
                )

                # Insert a Phase 8.4 legacy AnalysisResult without progress_aggregation
                # and two malformed AnalysisResult rows directly in DB.
                async with AsyncSessionLocal() as session:
                    legacy_row = AnalysisResult(
                        project_id=p_id,
                        activity_id=a_id,
                        analysis_type=VISION_ANALYSIS_TYPE,
                        confidence=0.81,
                        model_version="mock:legacy",
                        result={
                            "analysis_job_id": 101,
                            "evidence_id": 202,
                            "provider_name": "mock",
                            "model_name": "legacy",
                            "media_type": "photo",
                            "scene_description": "Legacy observation before deterministic aggregation.",
                            "observed_stage": "superstructure",
                            "components": [
                                {
                                    "component_type": "Columns",
                                    "assessable": True,
                                    "visual_observation": "Columns erected.",
                                    "confidence": 0.81,
                                    "evidence_refs": ["image_001"],
                                    "visibility_limitations": [],
                                }
                            ],
                            "visibility_limitations": [],
                            "missing_visual_evidence": [],
                            "overall_confidence": 0.81,
                            "cannot_assess_reason": None,
                            "evidence_refs": ["image_001"],
                            "frame_timestamps_seconds": [],
                        },
                    )
                    malformed_vision_row = AnalysisResult(
                        project_id=p_id,
                        activity_id=a_id,
                        analysis_type=VISION_ANALYSIS_TYPE,
                        confidence=0.5,
                        model_version="mock:corrupt",
                        result={
                            "scene_description": "Corrupted schema AIzaSecretPathValue",
                            "observed_stage": "invalid_stage_name",
                            "components": "not-a-list",
                            "overall_confidence": 2.5,
                        },
                    )
                    malformed_agg_row = AnalysisResult(
                        project_id=p_id,
                        activity_id=a_id,
                        analysis_type=VISION_ANALYSIS_TYPE,
                        confidence=0.8,
                        model_version="mock:corrupt-agg",
                        result={
                            "scene_description": "Valid observation with corrupt aggregation block.",
                            "observed_stage": "superstructure",
                            "components": [],
                            "overall_confidence": 0.8,
                            "progress_aggregation": {
                                "status": "insufficient_evidence",
                                "estimated_progress": 50.0,
                                "insufficiency_reasons": [],
                            },
                        },
                    )
                    session.add_all([legacy_row, malformed_vision_row, malformed_agg_row])
                    await session.commit()
                    await session.refresh(legacy_row)
                    await session.refresh(malformed_vision_row)
                    await session.refresh(malformed_agg_row)
                    legacy_id = legacy_row.id
                    malformed_vision_id = malformed_vision_row.id
                    malformed_agg_id = malformed_agg_row.id

                # 11. Legacy AnalysisResult returns cleanly without fabricated diagnostics
                leg_resp = await client.get(
                    f"/api/projects/{p_id}/analysis-results/{legacy_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert leg_resp.status_code == 200
                leg_data = leg_resp.json()
                assert leg_data["has_aggregation_diagnostics"] is False
                assert leg_data["progress_aggregation"] is None
                assert leg_data["result"]["observed_stage"] == "superstructure"

                leg_agg_resp = await client.get(
                    f"/api/projects/{p_id}/analysis-results/{legacy_id}/progress-aggregation",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert leg_agg_resp.status_code == 404

                # 12. Malformed stored JSON fails safely with sanitized detail (no tracebacks/secrets)
                bad_vis_resp = await client.get(
                    f"/api/projects/{p_id}/analysis-results/{malformed_vision_id}",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert bad_vis_resp.status_code == 500
                assert bad_vis_resp.json() == {
                    "detail": "Stored analysis result data is invalid."
                }
                assert "AIzaSecretPathValue" not in bad_vis_resp.text
                assert "ValidationError" not in bad_vis_resp.text

                bad_agg_resp = await client.get(
                    f"/api/projects/{p_id}/analysis-results/{malformed_agg_id}/progress-aggregation",
                    headers={"Authorization": f"Bearer {pm_token}"},
                )
                assert bad_agg_resp.status_code == 500
                assert bad_agg_resp.json() == {
                    "detail": "Stored analysis result data is invalid."
                }
        finally:
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())
