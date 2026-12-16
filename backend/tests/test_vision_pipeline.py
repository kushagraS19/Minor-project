import asyncio
from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path
import tempfile
import uuid

import cv2
import httpx
import numpy as np
from PIL import Image
import pytest
from sqlalchemy import delete, func, select

from app.api.routes.analysis import get_analysis_vision_provider
from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.evidence import Evidence
from app.models.progress_record import ProgressRecord
from app.models.rag_document import RagDocument
from app.models.user import User
from app.services import ai_factory, progress_aggregation_service, rag_indexing_service
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    DisabledEmbeddingProvider,
    EmbeddingResponse,
)
from app.services.analysis_service import (
    InvalidAnalysisJobStateError,
    VISION_ANALYSIS_TYPE,
    execute_vision_analysis_job,
    execute_vision_analysis_pipeline,
    request_evidence_analysis,
)
from app.services.gemini_vision_provider import GeminiVisionProvider
from app.services.vision_providers import DisabledVisionProvider, MockVisionProvider


class _Mock768EmbeddingProvider(BaseEmbeddingProvider):
    name = "mock-768"

    def __init__(self) -> None:
        super().__init__(
            model_name="mock-embedding-768",
            output_dimensionality=settings.EMBEDDING_DIMENSION,
        )

    async def generate_embedding(
        self,
        text: str,
        timeout_seconds: float | None = None,
    ) -> EmbeddingResponse:
        vector = [0.001 for _ in range(settings.EMBEDDING_DIMENSION)]
        vector[0] = 1.0
        return EmbeddingResponse(
            success=True,
            provider_name=self.name,
            model_name=self.model_name,
            embedding=vector,
            dimensions=len(vector),
        )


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


def _make_mp4_bytes(tmp_path: Path) -> bytes:
    mp4_path = tmp_path / f"sample_{_unique_suffix()}.mp4"
    writer = cv2.VideoWriter(
        str(mp4_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240)
    )
    assert writer.isOpened()
    try:
        # 3 seconds at 10 fps so default 2.0s sampling yields frames at t=0.0s and t=2.0s
        for sec_idx in range(3):
            frame = np.full((240, 320, 3), 235, dtype=np.uint8)
            for y in range(0, 240, 24):
                for x in range(0, 320, 24):
                    if ((x // 24) + (y // 24)) % 2 == 0:
                        frame[y : y + 24, x : x + 24] = (30, 60, 110)
            cv2.rectangle(
                frame,
                (20 + sec_idx * 90, 30),
                (85 + sec_idx * 90, 200),
                (0, 180, 255),
                -1,
            )
            for _ in range(10):
                writer.write(frame)
    finally:
        writer.release()
    return mp4_path.read_bytes()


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
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return reg.json()["id"], login.json()["access_token"]


async def _setup_project_and_activity(
    client: httpx.AsyncClient,
    pm_token: str,
    eng_id: int,
    name: str,
) -> tuple[int, int]:
    proj = await client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": name,
            "planned_start_date": "2026-01-01",
            "planned_end_date": "2026-12-31",
            "site_latitude": 28.6139,
            "site_longitude": 77.2090,
            "geofence_radius_meters": 200.0,
        },
    )
    assert proj.status_code == 201
    p_id = proj.json()["id"]

    assert (
        await client.post(
            f"/api/projects/{p_id}/assignments",
            headers={"Authorization": f"Bearer {pm_token}"},
            json={"engineer_id": eng_id},
        )
    ).status_code == 201

    act = await client.post(
        f"/api/projects/{p_id}/activities",
        headers={"Authorization": f"Bearer {pm_token}"},
        json={
            "name": "First Floor Columns",
            "planned_start_date": "2026-02-01",
            "planned_end_date": "2026-02-28",
        },
    )
    assert act.status_code == 201
    return p_id, act.json()["id"]


def test_image_and_video_vision_pipeline_persistence_rag_and_isolation(tmp_path: Path, monkeypatch):
    """Verify full image/video vision pipeline, AnalysisResult persistence, no ProgressRecords, and RAG sync."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm1 = f"vp_pm1_{suffix}"
    pm2 = f"vp_pm2_{suffix}"
    eng1 = f"vp_eng1_{suffix}"
    eng2 = f"vp_eng2_{suffix}"

    async def run():
        mock_emb = _Mock768EmbeddingProvider()
        active_emb: list[BaseEmbeddingProvider] = [mock_emb]
        monkeypatch.setattr(ai_factory, "get_embedding_provider", lambda: active_emb[0])

        mock_vision = MockVisionProvider()
        app.dependency_overrides[get_analysis_vision_provider] = lambda: mock_vision

        temp_dir = Path(tempfile.gettempdir())
        before_tmp = {p.name for p in temp_dir.iterdir() if p.suffix in (".jpg", ".mp4")}

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm1_token = await _register_and_login(client, pm1, "project_manager")
                _, pm2_token = await _register_and_login(client, pm2, "project_manager")
                eng1_id, eng1_token = await _register_and_login(client, eng1, "site_engineer")
                _, eng2_token = await _register_and_login(client, eng2, "site_engineer")

                p1_id, a1_id = await _setup_project_and_activity(
                    client, pm1_token, eng1_id, f"Vision Site 1 {suffix}"
                )
                p2_id, _ = await _setup_project_and_activity(
                    client, pm2_token, eng1_id, f"Vision Site 2 {suffix}"
                )

                # 1. Upload valid photo evidence
                raw_jpeg = _make_jpeg_bytes()
                raw_jpeg_sha = hashlib.sha256(raw_jpeg).hexdigest()
                ev_photo = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(a1_id),
                        "captured_at": datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("columns.jpg", raw_jpeg, "image/jpeg")},
                )
                assert ev_photo.status_code == 201
                photo_ev_id = ev_photo.json()["id"]

                # Permissions preserved on ?execute=true
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{photo_ev_id}/analysis?execute=true"
                    )
                ).status_code == 401
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{photo_ev_id}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {pm1_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        f"/api/projects/{p1_id}/evidence/{photo_ev_id}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {eng2_token}"},
                    )
                ).status_code == 403
                assert (
                    await client.post(
                        f"/api/projects/{p2_id}/evidence/{photo_ev_id}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {eng1_token}"},
                    )
                ).status_code == 404

                # 2. Assigned engineer executes image vision pipeline via existing endpoint
                exec_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence/{photo_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert exec_resp.status_code == 201
                job_data = exec_resp.json()
                assert job_data["status"] == "completed"
                assert job_data["provider_name"] == "mock"
                assert job_data["failure_reason"] is None
                assert job_data["started_at"] is not None
                assert job_data["completed_at"] is not None

                async with AsyncSessionLocal() as session:
                    stored_ev = await session.get(Evidence, photo_ev_id)
                    stored_file = Path(settings.UPLOAD_DIR) / stored_ev.file_path
                    assert hashlib.sha256(stored_file.read_bytes()).hexdigest() == raw_jpeg_sha

                    results = (
                        await session.execute(
                            select(AnalysisResult).where(AnalysisResult.project_id == p1_id)
                        )
                    ).scalars().all()
                    assert len(results) == 1
                    res_row = results[0]
                    assert res_row.analysis_type == VISION_ANALYSIS_TYPE
                    assert res_row.confidence == pytest.approx(0.82)
                    assert res_row.model_version == "mock:mock-vision"
                    assert res_row.result["analysis_job_id"] == job_data["id"]
                    assert res_row.result["evidence_id"] == photo_ev_id
                    assert res_row.result["observed_stage"] == "superstructure"
                    assert res_row.result["components"][0]["component_type"] == "Columns"
                    assert "progress_percentage" not in res_row.result
                    assert res_row.result["progress_aggregation"]["status"] == "insufficient_evidence"
                    assert len(res_row.result["progress_aggregation"]["component_estimates"]) == 7
                    assert res_row.result["progress_aggregation"]["assessable_component_count"] == 1
                    assert len(res_row.result["progress_aggregation"]["insufficiency_reasons"]) >= 1

                    # Default MockVisionProvider has insufficient component coverage -> no ProgressRecord
                    pr_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(ProgressRecord.project_id == p1_id)
                        )
                    ).scalar_one()
                    assert pr_count == 0

                    # RAG indexed analysis_result strictly inside p1 without raw media or paths
                    p1_rag_ar = (
                        await session.execute(
                            select(RagDocument).where(
                                RagDocument.project_id == p1_id,
                                RagDocument.source_type == "analysis_result",
                            )
                        )
                    ).scalars().all()
                    assert len(p1_rag_ar) == 1
                    assert "Columns" in p1_rag_ar[0].content
                    assert str(tmp_path) not in p1_rag_ar[0].content

                    p2_rag_ar = (
                        await session.execute(
                            select(RagDocument).where(
                                RagDocument.project_id == p2_id,
                                RagDocument.source_type == "analysis_result",
                            )
                        )
                    ).scalars().all()
                    assert p2_rag_ar == []

                    # Cannot re-execute an already completed job
                    with pytest.raises(InvalidAnalysisJobStateError):
                        await execute_vision_analysis_job(
                            session, job_data["id"], vision_provider=mock_vision
                        )

                # 3. Video upload + execution with frame timestamps AND failing RAG sync
                active_emb[0] = DisabledEmbeddingProvider(reason="RAG temporarily disabled.")
                mp4_bytes = _make_mp4_bytes(tmp_path)
                ev_video = await client.post(
                    f"/api/projects/{p1_id}/evidence",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                    data={
                        "activity_id": str(a1_id),
                        "captured_at": datetime(2026, 2, 11, 10, 0, tzinfo=timezone.utc).isoformat(),
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("walkthrough.mp4", mp4_bytes, "video/mp4")},
                )
                assert ev_video.status_code == 201
                video_ev_id = ev_video.json()["id"]

                vid_exec_resp = await client.post(
                    f"/api/projects/{p1_id}/evidence/{video_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng1_token}"},
                )
                assert vid_exec_resp.status_code == 201
                vid_job = vid_exec_resp.json()
                assert vid_job["status"] == "completed"

                async with AsyncSessionLocal() as session:
                    results = (
                        await session.execute(
                            select(AnalysisResult)
                            .where(AnalysisResult.project_id == p1_id)
                            .order_by(AnalysisResult.id.asc())
                        )
                    ).scalars().all()
                    assert len(results) == 2
                    vid_res = results[1]
                    assert vid_res.result["media_type"] == "video"
                    assert vid_res.result["frame_timestamps_seconds"] == [0.0, 2.0]
                    assert vid_res.result["evidence_refs"] == [
                        "frame_001@t=0.00s",
                        "frame_002@t=2.00s",
                    ]
        finally:
            app.dependency_overrides.clear()
            after_tmp = {p.name for p in temp_dir.iterdir() if p.suffix in (".jpg", ".mp4")}
            assert after_tmp == before_tmp
            await _cleanup_users(pm1, pm2, eng1, eng2)
            await engine.dispose()

    asyncio.run(run())


def test_vision_pipeline_failures_corrupt_media_timeouts_and_atomic_completion(
    tmp_path: Path, monkeypatch
):
    """Verify safe failure handling for corrupt media, disabled/failing/timeout providers, malformed output, inconsistent relations, and DB persistence errors."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"vf_pm_{suffix}"
    eng = f"vf_eng_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory, "get_embedding_provider", lambda: DisabledEmbeddingProvider()
        )
        current_vision: list = [DisabledVisionProvider(reason="Gemini API key is not configured.")]
        app.dependency_overrides[get_analysis_vision_provider] = lambda: current_vision[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng, "site_engineer")
                p_id, a_id = await _setup_project_and_activity(
                    client, pm_token, eng_id, f"Failure Site {suffix}"
                )

                # Upload corrupt JPEG bytes (accepted by upload MIME check, rejected by Phase 8.2)
                corrupt_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-10T09:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("broken.jpg", b"not-a-real-jpeg", "image/jpeg")},
                )
                assert corrupt_ev_resp.status_code == 201
                corrupt_ev_id = corrupt_ev_resp.json()["id"]

                # Upload valid JPEG bytes for provider/persistence failure checks
                valid_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-10T10:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("valid.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert valid_ev_resp.status_code == 201
                valid_ev_id = valid_ev_resp.json()["id"]

                # 1. Disabled provider -> job fails safely, zero AnalysisResult rows
                disabled_res = await client.post(
                    f"/api/projects/{p_id}/evidence/{valid_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert disabled_res.status_code == 201
                assert disabled_res.json()["status"] == "failed"
                assert "not configured" in disabled_res.json()["failure_reason"]

                # 2. Corrupt media with MockVisionProvider -> job fails safely without leaking path
                current_vision[0] = MockVisionProvider()
                corrupt_res = await client.post(
                    f"/api/projects/{p_id}/evidence/{corrupt_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert corrupt_res.status_code == 201
                assert corrupt_res.json()["status"] == "failed"
                assert "Corrupt or unreadable image" in corrupt_res.json()["failure_reason"]
                assert str(tmp_path) not in corrupt_res.json()["failure_reason"]

                # 3. Gemini timeout via MockTransport -> job fails safely without leaking secret
                secret_key = "AIzaSecretVisionPipelineKey999"

                def timeout_handler(request: httpx.Request) -> httpx.Response:
                    raise httpx.ReadTimeout("Timeout", request=request)

                current_vision[0] = GeminiVisionProvider(
                    api_key=secret_key, transport=httpx.MockTransport(timeout_handler)
                )
                timeout_res = await client.post(
                    f"/api/projects/{p_id}/evidence/{valid_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert timeout_res.status_code == 201
                assert timeout_res.json()["status"] == "failed"
                assert timeout_res.json()["failure_reason"] == "Vision analysis request timed out."
                assert secret_key not in str(timeout_res.json())

                # 4. Malformed provider output -> job fails safely
                current_vision[0] = MockVisionProvider(
                    canned_data={"scene_description": "Missing required keys"}
                )
                malformed_res = await client.post(
                    f"/api/projects/{p_id}/evidence/{valid_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert malformed_res.status_code == 201
                assert malformed_res.json()["status"] == "failed"

                # 5. Provider failure -> job fails safely
                current_vision[0] = MockVisionProvider(
                    should_fail=True, error_message="Upstream vision service error."
                )
                fail_res = await client.post(
                    f"/api/projects/{p_id}/evidence/{valid_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert fail_res.status_code == 201
                assert fail_res.json()["status"] == "failed"
                assert fail_res.json()["failure_reason"] == "Upstream vision service error."

                # 6. Inconsistent job/activity relationship -> marks failed safely
                async with AsyncSessionLocal() as session:
                    other_act = Activity(
                        project_id=p_id,
                        name="Secondary Activity",
                        planned_start_date=datetime(2026, 2, 1, tzinfo=timezone.utc).date(),
                        planned_end_date=datetime(2026, 2, 20, tzinfo=timezone.utc).date(),
                    )
                    session.add(other_act)
                    await session.flush()

                    bad_job = AnalysisJob(
                        evidence_id=valid_ev_id,
                        project_id=p_id,
                        activity_id=other_act.id,  # Mismatch with evidence.activity_id!
                        requested_by_id=eng_id,
                        status="pending",
                    )
                    session.add(bad_job)
                    await session.commit()
                    await session.refresh(bad_job)

                    failed_bad_rel, res_obj = await execute_vision_analysis_job(
                        session, bad_job.id, vision_provider=MockVisionProvider()
                    )
                    assert res_obj is None
                    assert failed_bad_rel.status == "failed"
                    assert "Inconsistent job" in (failed_bad_rel.failure_reason or "")

                # 7. DB persistence failure -> job MUST NOT be marked completed
                async with AsyncSessionLocal() as session:
                    eng_user = await session.get(User, eng_id)
                    pending_job = await request_evidence_analysis(
                        session, p_id, valid_ev_id, eng_user, sync_rag=False
                    )

                    async def failing_flush(*args, **kwargs):
                        raise RuntimeError("Simulated DB flush error during AnalysisResult write")

                    monkeypatch.setattr(session, "flush", failing_flush)
                    failed_persist_job, failed_res_obj = await execute_vision_analysis_job(
                        session, pending_job.id, vision_provider=MockVisionProvider()
                    )
                    assert failed_res_obj is None
                    assert failed_persist_job.status == "failed"
                    assert (
                        failed_persist_job.failure_reason
                        == "Failed to persist vision analysis result safely."
                    )

                # Confirm ZERO AnalysisResult and ProgressRecord rows persisted across all failures
                async with AsyncSessionLocal() as session:
                    ar_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(AnalysisResult)
                            .where(AnalysisResult.project_id == p_id)
                        )
                    ).scalar_one()
                    assert ar_count == 0

                    pr_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(ProgressRecord.project_id == p_id)
                        )
                    ).scalar_one()
                    assert pr_count == 0
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm, eng)
            await engine.dispose()

    asyncio.run(run())


def _make_full_rcc_canned_observation(
    *,
    observed_stage: str = "superstructure",
    confidence: float = 0.85,
    evidence_refs: list[str] | None = None,
) -> dict:
    """Return multi-component observations sufficient for deterministic RCC aggregation."""
    refs = evidence_refs or ["image_001"]
    return {
        "scene_description": "Multi-component structural and masonry RCC building view.",
        "observed_stage": observed_stage,
        "components": [
            {
                "component_type": "Foundations",
                "assessable": True,
                "visual_observation": "Foundation footings cured and completed.",
                "confidence": 0.90,
                "evidence_refs": list(refs),
            },
            {
                "component_type": "Columns",
                "assessable": True,
                "visual_observation": "RCC columns poured and cured on lower floor.",
                "confidence": 0.88,
                "evidence_refs": list(refs),
            },
            {
                "component_type": "Beams",
                "assessable": True,
                "visual_observation": "Beam reinforcement and shuttering formwork in place.",
                "confidence": 0.84,
                "evidence_refs": list(refs),
            },
            {
                "component_type": "Slabs",
                "assessable": True,
                "visual_observation": "Slab formwork installed prior to pour.",
                "confidence": 0.82,
                "evidence_refs": list(refs),
            },
            {
                "component_type": "Brickwork",
                "assessable": True,
                "visual_observation": "Partial masonry brickwork ongoing.",
                "confidence": 0.80,
                "evidence_refs": list(refs),
            },
        ],
        "visibility_limitations": [],
        "missing_visual_evidence": ["Plastering and finishing elevations"],
        "overall_confidence": confidence,
        "cannot_assess_reason": None,
    }


def test_vision_pipeline_automatic_progress_integration_and_reliability(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Verify P0.1 automatic vision->progress integration, manual authority, idempotency, and error tolerance."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm = f"vp_pm_{suffix}"
    other_pm = f"vp_opm_{suffix}"
    eng = f"vp_eng_{suffix}"
    unassigned_eng = f"vp_ueng_{suffix}"

    async def run():
        monkeypatch.setattr(
            ai_factory, "get_embedding_provider", lambda: _Mock768EmbeddingProvider()
        )
        current_vision: list = [
            MockVisionProvider(canned_data=_make_full_rcc_canned_observation())
        ]
        app.dependency_overrides[get_analysis_vision_provider] = lambda: current_vision[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                _, pm_token = await _register_and_login(client, pm, "project_manager")
                _, other_pm_token = await _register_and_login(
                    client, other_pm, "project_manager"
                )
                eng_id, eng_token = await _register_and_login(
                    client, eng, "site_engineer"
                )
                _, unassigned_token = await _register_and_login(
                    client, unassigned_eng, "site_engineer"
                )
                p_id, a_id = await _setup_project_and_activity(
                    client, pm_token, eng_id, f"Integration Site {suffix}"
                )
                p2_id, _ = await _setup_project_and_activity(
                    client, other_pm_token, eng_id, f"Other Integration Site {suffix}"
                )

                # 1. Successful image vision analysis -> automatic ProgressRecord(ai_estimate)
                img_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T09:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("site_photo.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert img_ev_resp.status_code == 201
                img_ev_id = img_ev_resp.json()["id"]

                img_job_resp = await client.post(
                    f"/api/projects/{p_id}/evidence/{img_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert img_job_resp.status_code == 201
                img_job_data = img_job_resp.json()
                assert img_job_data["status"] == "completed"
                assert img_job_data["failure_reason"] is None

                async with AsyncSessionLocal() as session:
                    img_res = (
                        await session.execute(
                            select(AnalysisResult)
                            .where(
                                AnalysisResult.project_id == p_id,
                                AnalysisResult.activity_id == a_id,
                            )
                            .order_by(AnalysisResult.id.desc())
                            .limit(1)
                        )
                    ).scalar_one()
                    agg_meta = img_res.result["progress_aggregation"]
                    assert agg_meta["status"] == "estimated"
                    assert agg_meta["observed_weight_ratio"] > 0.60
                    assert agg_meta["effective_coverage_ratio"] >= 0.60
                    assert agg_meta["assessable_component_count"] == 5
                    assert len(agg_meta["component_estimates"]) == 7
                    assert agg_meta["calculation_summary"]

                    img_pr = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id == img_job_data["id"],
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one()
                    assert img_pr.evidence_id == img_ev_id
                    assert img_pr.confidence_score == pytest.approx(0.85)
                    assert img_pr.progress_percentage == pytest.approx(
                        agg_meta["estimated_progress"]
                    )
                    assert img_pr.remaining_work_estimate is not None
                    assert agg_meta["calculation_summary"] in (img_pr.notes or "")
                    assert agg_meta["progress_record_id"] == img_pr.id

                    act_row = await session.get(Activity, a_id)
                    assert act_row is not None
                    assert img_pr.approval_status == "pending_approval"
                    assert act_row.progress == pytest.approx(0.0)

                    rag_types = set(
                        (
                            await session.execute(
                                select(RagDocument.source_type).where(
                                    RagDocument.project_id == p_id
                                )
                            )
                        ).scalars().all()
                    )
                    assert {"analysis_job", "analysis_result", "progress_record"}.issubset(
                        rag_types
                    )

                # 2. Successful video vision analysis -> automatic ProgressRecord(ai_estimate)
                current_vision[0] = MockVisionProvider(
                    canned_data=_make_full_rcc_canned_observation(
                        evidence_refs=["frame_001@t=0.00s", "frame_002@t=2.00s"]
                    )
                )
                vid_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T10:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={
                        "file": (
                            "site_walk.mp4",
                            _make_mp4_bytes(tmp_path),
                            "video/mp4",
                        )
                    },
                )
                assert vid_ev_resp.status_code == 201
                vid_ev_id = vid_ev_resp.json()["id"]

                vid_job_resp = await client.post(
                    f"/api/projects/{p_id}/evidence/{vid_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert vid_job_resp.status_code == 201
                vid_job_data = vid_job_resp.json()
                assert vid_job_data["status"] == "completed"

                async with AsyncSessionLocal() as session:
                    vid_res = (
                        await session.execute(
                            select(AnalysisResult)
                            .where(
                                AnalysisResult.project_id == p_id,
                                AnalysisResult.activity_id == a_id,
                            )
                            .order_by(AnalysisResult.id.desc())
                            .limit(1)
                        )
                    ).scalar_one()
                    assert vid_res.result["media_type"] == "video"
                    assert vid_res.result["progress_aggregation"]["status"] == "estimated"

                    vid_pr = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id == vid_job_data["id"],
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one()
                    assert vid_pr.evidence_id == vid_ev_id
                    assert vid_pr.confidence_score == pytest.approx(0.85)

                    # 3. Duplicate processing does not create duplicate ProgressRecord
                    _, dup_pr, created_dup = (
                        await progress_aggregation_service.aggregate_and_persist_ai_progress(
                            session, vid_res.id
                        )
                    )
                    assert created_dup is False
                    assert dup_pr is not None
                    assert dup_pr.id == vid_pr.id

                    vid_pr_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(
                                ProgressRecord.analysis_job_id == vid_job_data["id"],
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one()
                    assert vid_pr_count == 1

                # 4. Manager-confirmed progress is never overwritten by subsequent AI estimates
                manual_resp = await client.post(
                    f"/api/projects/{p_id}/activities/{a_id}/progress/confirm",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "progress_percentage": 88.0,
                        "notes": "Manager verified structural milestone.",
                    },
                )
                assert manual_resp.status_code == 201

                current_vision[0] = MockVisionProvider(
                    canned_data=_make_full_rcc_canned_observation(
                        observed_stage="foundation", confidence=0.80
                    )
                )
                img2_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T11:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("lower_photo.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert img2_ev_resp.status_code == 201
                img2_ev_id = img2_ev_resp.json()["id"]

                img2_job_resp = await client.post(
                    f"/api/projects/{p_id}/evidence/{img2_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert img2_job_resp.status_code == 201
                assert img2_job_resp.json()["status"] == "completed"

                async with AsyncSessionLocal() as session:
                    act_after_manual = await session.get(Activity, a_id)
                    assert act_after_manual is not None
                    assert act_after_manual.progress == pytest.approx(88.0)

                    img2_pr = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id == img2_job_resp.json()["id"],
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one()
                    assert img2_pr.progress_percentage < 88.0

                # 5. Insufficient evidence completes vision job without ProgressRecord
                img3_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T12:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("partial.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert img3_ev_resp.status_code == 201
                img3_ev_id = img3_ev_resp.json()["id"]

                async with AsyncSessionLocal() as session:
                    eng_user = await session.get(User, eng_id)
                    insuff_job = await request_evidence_analysis(
                        session, p_id, img3_ev_id, eng_user, sync_rag=False
                    )
                    insuff_outcome = await execute_vision_analysis_pipeline(
                        session,
                        insuff_job.id,
                        vision_provider=MockVisionProvider(),  # Only Columns -> insufficient
                    )
                    assert insuff_outcome.job.status == "completed"
                    assert insuff_outcome.job.failure_reason is None
                    assert insuff_outcome.analysis_result is not None
                    assert insuff_outcome.progress_record is None
                    assert insuff_outcome.aggregation_error is None
                    assert (
                        insuff_outcome.analysis_result.result["progress_aggregation"][
                            "status"
                        ]
                        == "insufficient_evidence"
                    )
                    assert (
                        len(
                            insuff_outcome.analysis_result.result[
                                "progress_aggregation"
                            ]["component_estimates"]
                        )
                        == 7
                    )
                    assert (
                        insuff_outcome.analysis_result.result["progress_aggregation"][
                            "assessable_component_count"
                        ]
                        == 1
                    )
                    assert (
                        len(
                            insuff_outcome.analysis_result.result[
                                "progress_aggregation"
                            ]["insufficiency_reasons"]
                        )
                        >= 1
                    )

                    insuff_pr_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(ProgressRecord.analysis_job_id == insuff_job.id)
                        )
                    ).scalar_one()
                    assert insuff_pr_count == 0

                # 6. Aggregation failure keeps AnalysisResult and completed AnalysisJob safely
                img4_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T13:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("agg_err.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert img4_ev_resp.status_code == 201
                img4_ev_id = img4_ev_resp.json()["id"]

                async def failing_create_ai_progress(*args, **kwargs):
                    raise RuntimeError("Simulated DB outage AIzaSecretTokenDoNotExpose")

                with monkeypatch.context() as m_agg:
                    m_agg.setattr(
                        progress_aggregation_service,
                        "create_ai_progress_record",
                        failing_create_ai_progress,
                    )
                    async with AsyncSessionLocal() as session:
                        eng_user = await session.get(User, eng_id)
                        agg_err_job = await request_evidence_analysis(
                            session, p_id, img4_ev_id, eng_user, sync_rag=False
                        )
                        agg_err_outcome = await execute_vision_analysis_pipeline(
                            session,
                            agg_err_job.id,
                            vision_provider=MockVisionProvider(
                                canned_data=_make_full_rcc_canned_observation()
                            ),
                        )
                        assert agg_err_outcome.job.status == "completed"
                        assert agg_err_outcome.job.failure_reason is None
                        assert agg_err_outcome.analysis_result is not None
                        assert agg_err_outcome.progress_record is None
                        assert (
                            agg_err_outcome.aggregation_error
                            == "Deterministic progress aggregation failed safely."
                        )
                        agg_err_meta = agg_err_outcome.analysis_result.result[
                            "progress_aggregation"
                        ]
                        assert agg_err_meta["status"] == "aggregation_failed"
                        assert "AIzaSecretTokenDoNotExpose" not in str(agg_err_meta)

                        persisted_ar = await session.get(
                            AnalysisResult, agg_err_outcome.analysis_result.id
                        )
                        assert persisted_ar is not None

                # 7. RAG indexing failure does not break vision analysis or AI progress creation
                img5_ev_resp = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(a_id),
                        "captured_at": "2026-02-12T14:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("rag_err.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert img5_ev_resp.status_code == 201
                img5_ev_id = img5_ev_resp.json()["id"]

                async def failing_rag_index(*args, **kwargs):
                    raise RuntimeError("Simulated RAG outage")

                current_vision[0] = MockVisionProvider(
                    canned_data=_make_full_rcc_canned_observation()
                )
                with monkeypatch.context() as m_rag:
                    m_rag.setattr(
                        rag_indexing_service,
                        "index_project_documents",
                        failing_rag_index,
                    )
                    rag_err_job_resp = await client.post(
                        f"/api/projects/{p_id}/evidence/{img5_ev_id}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                    assert rag_err_job_resp.status_code == 201
                    assert rag_err_job_resp.json()["status"] == "completed"

                async with AsyncSessionLocal() as session:
                    rag_err_pr = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id
                                == rag_err_job_resp.json()["id"],
                                ProgressRecord.source == "ai_estimate",
                            )
                        )
                    ).scalar_one_or_none()
                    assert rag_err_pr is not None

                # 8. Permission and cross-project protections remain enforced
                unassigned_analysis = await client.post(
                    f"/api/projects/{p_id}/evidence/{img_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {unassigned_token}"},
                )
                assert unassigned_analysis.status_code == 403

                non_owner_progress = await client.get(
                    f"/api/projects/{p_id}/activities/{a_id}/progress",
                    headers={"Authorization": f"Bearer {other_pm_token}"},
                )
                assert non_owner_progress.status_code == 403

                cross_project_analysis = await client.post(
                    f"/api/projects/{p2_id}/evidence/{img_ev_id}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert cross_project_analysis.status_code == 404
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm, other_pm, eng, unassigned_eng)
            await engine.dispose()

    asyncio.run(run())
