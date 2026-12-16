import asyncio
from datetime import date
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
from app.models.rag_document import RagDocument
from app.models.user import User
from app.schemas.progress import ManualProgressConfirmRequest, ProgressSource
from app.schemas.vision import (
    APPROVED_COMPONENT_NAMES,
    ConstructionComponentType,
    ConstructionStage,
    VisionComponentObservation,
    VisionObservationPayload,
)
from app.services import ai_factory
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    DisabledEmbeddingProvider,
    EmbeddingResponse,
)
from app.services.delay_service import assess_activity_delay
from app.services.progress_aggregation_service import (
    DEFAULT_RCC_COMPONENT_WEIGHTS,
    AggregationStatus,
    ComponentAssessabilityStatus,
    ProgressAggregationConfig,
    aggregate_and_persist_ai_progress,
    estimate_activity_progress_from_observation,
)
from app.services.progress_service import confirm_activity_progress
from app.services.vision_providers import MockVisionProvider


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


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (240, 240), (220, 220, 220))
    for y in range(0, 240, 24):
        for x in range(0, 240, 24):
            if ((x // 24) + (y // 24)) % 2 == 0:
                for py in range(y, min(y + 24, 240)):
                    for px in range(x, min(x + 24, 240)):
                        img.putpixel((px, py), (30, 70, 130))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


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


def test_total_scope_aggregation_weights_partial_assessability_and_reproducibility():
    """Verify total-scope normalization explicitly discounts missing/unassessable weight and preserves component estimates."""
    assert sum(DEFAULT_RCC_COMPONENT_WEIGHTS.values()) == pytest.approx(1.0)
    assert set(DEFAULT_RCC_COMPONENT_WEIGHTS.keys()) == {
        ConstructionComponentType(name) for name in APPROVED_COMPONENT_NAMES
    }

    # Observe Foundations (0.15, cured=95%), Columns (0.15, poured=80%), Beams (0.12, formwork=55%),
    # Slabs (0.18, rebar=35%), Brickwork (partially assessable, w=0.15, partial=50%, effective_weight=0.075),
    # Plastering (not assessable -> 0 verified credit), Finishing (not visible -> 0 verified credit).
    # Effective coverage = (0.15 + 0.15 + 0.12 + 0.18 + 0.075) / 1.00 = 0.675 >= 0.60
    obs = VisionObservationPayload(
        scene_description="RCC frame with completed foundations, poured columns, beam shuttering, slab rebar, and partial brickwork.",
        observed_stage=ConstructionStage.SUPERSTRUCTURE,
        components=[
            VisionComponentObservation(
                component_type=ConstructionComponentType.FOUNDATIONS,
                assessable=True,
                visual_observation="Foundations cured and completed.",
                confidence=0.92,
                evidence_refs=["frame_001@t=0.00s"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.COLUMNS,
                assessable=True,
                visual_observation="Columns concrete poured across north bay.",
                confidence=0.90,
                evidence_refs=["frame_001@t=0.00s"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.BEAMS,
                assessable=True,
                visual_observation="Beam formwork erected for floor framing.",
                confidence=0.85,
                evidence_refs=["frame_001@t=0.00s"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.SLABS,
                assessable=True,
                visual_observation="Slab rebar reinforcement tied in east bay.",
                confidence=0.80,
                evidence_refs=["frame_002@t=2.00s"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.BRICKWORK,
                assessable=True,
                visual_observation="Partial infill brickwork visible behind staging.",
                confidence=0.58,
                evidence_refs=["frame_002@t=2.00s"],
                visibility_limitations=["Partially obscured by scaffolding."],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.PLASTERING,
                assessable=False,
                visual_observation="Cannot assess plastering due to shadow.",
                confidence=0.20,
                evidence_refs=["frame_002@t=2.00s"],
                visibility_limitations=["Deep shadow."],
            ),
        ],
        visibility_limitations=[],
        missing_visual_evidence=["Interior rooms not captured."],
        overall_confidence=0.81,
        cannot_assess_reason=None,
    )

    result_1 = estimate_activity_progress_from_observation(
        obs, media_type="video", frame_count=2
    )
    result_2 = estimate_activity_progress_from_observation(
        obs, media_type="video", frame_count=2
    )

    assert result_1 == result_2
    assert result_1.status == AggregationStatus.ESTIMATED
    assert result_1.model_confidence == pytest.approx(0.81)
    assert result_1.assessable_component_count == 5
    # Observed raw weight = 0.15 + 0.15 + 0.12 + 0.18 + 0.15 = 0.75; missing/unassessable = 0.25
    assert result_1.observed_weight_ratio == pytest.approx(0.75)
    assert result_1.effective_coverage_ratio == pytest.approx(0.675)
    assert result_1.missing_or_unassessable_weight_ratio == pytest.approx(0.25)

    by_type = {c.component_type: c for c in result_1.component_estimates}
    assert by_type[ConstructionComponentType.FOUNDATIONS].estimated_progress == pytest.approx(95.0)
    assert by_type[ConstructionComponentType.COLUMNS].estimated_progress == pytest.approx(80.0)
    assert by_type[ConstructionComponentType.BRICKWORK].assessability_status == ComponentAssessabilityStatus.PARTIALLY_ASSESSABLE
    assert by_type[ConstructionComponentType.BRICKWORK].effective_weight == pytest.approx(0.075)
    assert by_type[ConstructionComponentType.PLASTERING].assessability_status == ComponentAssessabilityStatus.NOT_ASSESSABLE
    assert by_type[ConstructionComponentType.PLASTERING].estimated_progress is None
    assert by_type[ConstructionComponentType.FINISHING].assessability_status == ComponentAssessabilityStatus.NOT_VISIBLE
    assert by_type[ConstructionComponentType.FINISHING].estimated_progress is None

    # Total-scope formula (denominator = 1.00, missing Plastering/Finishing get 0 verified credit):
    # (0.15*95 + 0.15*80 + 0.12*55 + 0.18*35 + 0.15*50 + 0 + 0) / 1.00 = 46.65%
    assert result_1.estimated_progress == pytest.approx(46.65)
    assert any("Missing/unassessable components" in note for note in result_1.uncertainty_notes)

    # Custom weights must shift calculation deterministically
    custom_weights = dict(DEFAULT_RCC_COMPONENT_WEIGHTS)
    custom_weights[ConstructionComponentType.FOUNDATIONS] = 0.30
    custom_weights[ConstructionComponentType.FINISHING] = 0.05
    custom_cfg = ProgressAggregationConfig(component_weights=custom_weights)
    weighted_res = estimate_activity_progress_from_observation(
        obs, media_type="video", frame_count=2, config=custom_cfg
    )
    assert weighted_res.estimated_progress > result_1.estimated_progress


def test_few_completed_components_cannot_produce_misleading_overall_estimate():
    """Verify observing only a few highly completed components returns INSUFFICIENT_EVIDENCE while preserving component estimates."""
    # 1. Only 2 highly completed components (Plastering 95%, Finishing 95%, weight = 0.25 < 0.60)
    two_completed = VisionObservationPayload(
        scene_description="Finished plastered wall section in one room.",
        observed_stage=ConstructionStage.FINISHING,
        components=[
            VisionComponentObservation(
                component_type=ConstructionComponentType.PLASTERING,
                assessable=True,
                visual_observation="Plastering cured and completed on west wall.",
                confidence=0.90,
                evidence_refs=["evidence_1_image"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.FINISHING,
                assessable=True,
                visual_observation="Finishing paint completed cleanly.",
                confidence=0.88,
                evidence_refs=["evidence_1_image"],
                visibility_limitations=[],
            ),
        ],
        visibility_limitations=[],
        missing_visual_evidence=["Structural frame and other bays not visible."],
        overall_confidence=0.89,
    )
    res_two = estimate_activity_progress_from_observation(two_completed, media_type="photo", frame_count=1)
    assert res_two.status == AggregationStatus.INSUFFICIENT_EVIDENCE
    assert res_two.estimated_progress is None
    assert res_two.observed_weight_ratio == pytest.approx(0.25)
    assert res_two.missing_or_unassessable_weight_ratio == pytest.approx(0.75)

    # Valid component-level estimates MUST remain available even when overall aggregation is insufficient
    by_type = {c.component_type: c for c in res_two.component_estimates}
    assert by_type[ConstructionComponentType.PLASTERING].estimated_progress == pytest.approx(95.0)
    assert by_type[ConstructionComponentType.FINISHING].estimated_progress == pytest.approx(95.0)
    assert by_type[ConstructionComponentType.COLUMNS].assessability_status == ComponentAssessabilityStatus.NOT_VISIBLE

    # 2. Only 3 highly completed structural components (Columns + Beams + Slabs = 0.45 < 0.60)
    three_completed = VisionObservationPayload(
        scene_description="Columns, beams, and slabs completed in one bay.",
        observed_stage=ConstructionStage.SUPERSTRUCTURE,
        components=[
            VisionComponentObservation(
                component_type=ConstructionComponentType.COLUMNS,
                assessable=True,
                visual_observation="Columns cured and stripped.",
                confidence=0.90,
                evidence_refs=["frame_001"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.BEAMS,
                assessable=True,
                visual_observation="Beams cured and completed.",
                confidence=0.88,
                evidence_refs=["frame_001"],
                visibility_limitations=[],
            ),
            VisionComponentObservation(
                component_type=ConstructionComponentType.SLABS,
                assessable=True,
                visual_observation="Slab cured and deshuttered.",
                confidence=0.87,
                evidence_refs=["frame_002"],
                visibility_limitations=[],
            ),
        ],
        visibility_limitations=[],
        missing_visual_evidence=[],
        overall_confidence=0.88,
    )
    res_three = estimate_activity_progress_from_observation(
        three_completed, media_type="video", frame_count=2
    )
    assert res_three.status == AggregationStatus.INSUFFICIENT_EVIDENCE
    assert res_three.estimated_progress is None
    by_three = {c.component_type: c for c in res_three.component_estimates}
    assert by_three[ConstructionComponentType.COLUMNS].estimated_progress == pytest.approx(95.0)
    assert by_three[ConstructionComponentType.BEAMS].estimated_progress == pytest.approx(95.0)
    assert by_three[ConstructionComponentType.SLABS].estimated_progress == pytest.approx(95.0)

    # 3. Four structural components covering exactly 0.60 weight all at 95% ->
    #    total-scope progress is 0.60 * 95 = 57.0%, NOT 95.0%!
    four_structural = three_completed.model_copy(
        update={
            "observed_stage": ConstructionStage.FINISHING,
            "components": [
                VisionComponentObservation(
                    component_type=ConstructionComponentType.FOUNDATIONS,
                    assessable=True,
                    visual_observation="Foundations cured and completed.",
                    confidence=0.90,
                    evidence_refs=["frame_001"],
                    visibility_limitations=[],
                ),
                *three_completed.components,
            ],
        }
    )
    res_four = estimate_activity_progress_from_observation(
        four_structural, media_type="video", frame_count=2
    )
    assert res_four.status == AggregationStatus.ESTIMATED
    assert res_four.estimated_progress == pytest.approx(57.0)

    # 4. Bare detection on single-component scoped activity never assumes 100%
    bare_cols = VisionObservationPayload(
        scene_description="Columns visible in bay.",
        observed_stage=ConstructionStage.SUPERSTRUCTURE,
        components=[
            VisionComponentObservation(
                component_type=ConstructionComponentType.COLUMNS,
                assessable=True,
                visual_observation="Columns visible in frame.",
                confidence=0.85,
                evidence_refs=["evidence_1_image"],
                visibility_limitations=[],
            )
        ],
        visibility_limitations=[],
        missing_visual_evidence=[],
        overall_confidence=0.85,
    )
    scoped_bare = estimate_activity_progress_from_observation(
        bare_cols, target_components=[ConstructionComponentType.COLUMNS]
    )
    assert scoped_bare.status == AggregationStatus.ESTIMATED
    assert scoped_bare.estimated_progress == pytest.approx(45.0)

    # Scoped multi-component activity with a missing component below 60% coverage -> INSUFFICIENT_EVIDENCE
    scoped_missing = estimate_activity_progress_from_observation(
        bare_cols,
        target_components=[
            ConstructionComponentType.COLUMNS,
            ConstructionComponentType.SLABS,
        ],
    )
    assert scoped_missing.status == AggregationStatus.INSUFFICIENT_EVIDENCE
    assert scoped_missing.estimated_progress is None


def test_progress_authority_delay_precedence_and_persistence(tmp_path: Path, monkeypatch):
    """Verify AI fallback when no manual record exists, manager authority precedence when both exist, duplicate protection, and RAG tolerance."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    suffix = _unique_suffix()
    pm_name = f"auth_pm_{suffix}"
    eng_name = f"auth_eng_{suffix}"

    async def run():
        mock_emb = _Mock768EmbeddingProvider()
        active_emb: list[BaseEmbeddingProvider] = [mock_emb]
        monkeypatch.setattr(ai_factory, "get_embedding_provider", lambda: active_emb[0])

        # 5 assessable components (Foundations 0.15, Columns 0.15, Beams 0.12, Slabs 0.18, Brickwork 0.15 = 0.75 weight)
        # In masonry stage (ceiling 78%), scope progress = (0.15*95 + 0.15*95 + 0.12*95 + 0.18*80 + 0.15*80)/1.00 = 66.30%
        rich_payload = {
            "scene_description": "Superstructure complete and brickwork laid across visible bays.",
            "observed_stage": ConstructionStage.MASONRY.value,
            "components": [
                {
                    "component_type": "Foundations",
                    "assessable": True,
                    "visual_observation": "Foundations cured and completed.",
                    "confidence": 0.90,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                },
                {
                    "component_type": "Columns",
                    "assessable": True,
                    "visual_observation": "Columns cured and deshuttered.",
                    "confidence": 0.90,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                },
                {
                    "component_type": "Beams",
                    "assessable": True,
                    "visual_observation": "Beams cured cleanly.",
                    "confidence": 0.88,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                },
                {
                    "component_type": "Slabs",
                    "assessable": True,
                    "visual_observation": "Slabs concrete poured.",
                    "confidence": 0.86,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                },
                {
                    "component_type": "Brickwork",
                    "assessable": True,
                    "visual_observation": "Brickwork wall laid on first floor.",
                    "confidence": 0.84,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                },
            ],
            "visibility_limitations": [],
            "missing_visual_evidence": ["Plastering and finishing not yet started."],
            "overall_confidence": 0.87,
            "cannot_assess_reason": None,
        }
        insufficient_payload = {
            "scene_description": "Single column corner visible.",
            "observed_stage": ConstructionStage.SUPERSTRUCTURE.value,
            "components": [
                {
                    "component_type": "Columns",
                    "assessable": True,
                    "visual_observation": "Columns cured and completed.",
                    "confidence": 0.90,
                    "evidence_refs": ["evidence_image"],
                    "visibility_limitations": [],
                }
            ],
            "visibility_limitations": [],
            "missing_visual_evidence": ["Remaining building components not visible."],
            "overall_confidence": 0.90,
            "cannot_assess_reason": None,
        }

        current_vision: list = [MockVisionProvider(canned_data=rich_payload)]
        app.dependency_overrides[get_analysis_vision_provider] = lambda: current_vision[0]

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                pm_id, pm_token = await _register_and_login(client, pm_name, "project_manager")
                eng_id, eng_token = await _register_and_login(client, eng_name, "site_engineer")

                proj_resp = await client.post(
                    "/api/projects",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": f"Authority Tower {suffix}",
                        "planned_start_date": "2026-01-01",
                        "planned_end_date": "2026-12-31",
                        "site_latitude": 28.6139,
                        "site_longitude": 77.2090,
                        "geofence_radius_meters": 200.0,
                    },
                )
                assert proj_resp.status_code == 201
                p_id = proj_resp.json()["id"]

                assert (
                    await client.post(
                        f"/api/projects/{p_id}/assignments",
                        headers={"Authorization": f"Bearer {pm_token}"},
                        json={"engineer_id": eng_id},
                    )
                ).status_code == 201

                # Activity A: NO manager confirmation exists -> AI estimate is used by delay detection
                act_ai_resp = await client.post(
                    f"/api/projects/{p_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Block A Construction",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-21",
                    },
                )
                assert act_ai_resp.status_code == 201
                act_ai_id = act_ai_resp.json()["id"]

                # Activity B: Automatic AI estimate (66.30%) arrives first, then manager confirms 20% ->
                # manager-confirmed 20% MUST retain precedence in delay detection!
                act_mgr_resp = await client.post(
                    f"/api/projects/{p_id}/activities",
                    headers={"Authorization": f"Bearer {pm_token}"},
                    json={
                        "name": "Block B Construction",
                        "planned_start_date": "2026-03-01",
                        "planned_end_date": "2026-03-21",
                    },
                )
                assert act_mgr_resp.status_code == 201
                act_mgr_id = act_mgr_resp.json()["id"]

                ev_a = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(act_ai_id),
                        "captured_at": "2026-03-11T09:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("block_a.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev_a.status_code == 201
                job_a_resp = await client.post(
                    f"/api/projects/{p_id}/evidence/{ev_a.json()['id']}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert job_a_resp.status_code == 201

                ev_b = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(act_mgr_id),
                        "captured_at": "2026-03-11T10:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("block_b.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev_b.status_code == 201
                job_b_resp = await client.post(
                    f"/api/projects/{p_id}/evidence/{ev_b.json()['id']}/analysis?execute=true",
                    headers={"Authorization": f"Bearer {eng_token}"},
                )
                assert job_b_resp.status_code == 201

                async with AsyncSessionLocal() as session:
                    pm_user = await session.get(User, pm_id)
                    results = (
                        await session.execute(
                            select(AnalysisResult)
                            .where(AnalysisResult.project_id == p_id)
                            .order_by(AnalysisResult.id.asc())
                        )
                    ).scalars().all()
                    ar_a, ar_b = results[0], results[1]

                    # Activity A (no manual confirmation): execute=true automatically created AI ProgressRecord (66.30%)
                    rec_a = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id == job_a_resp.json()["id"],
                                ProgressRecord.source == ProgressSource.AI_ESTIMATE.value,
                            )
                        )
                    ).scalar_one_or_none()
                    assert rec_a is not None
                    assert rec_a.evidence_id == ev_a.json()["id"]
                    assert rec_a.progress_percentage == pytest.approx(66.30)

                    # Calling aggregation again for the same AnalysisResult returns existing record without duplicating
                    agg_a, rec_a_dup, created_a_dup = await aggregate_and_persist_ai_progress(session, ar_a.id)
                    assert created_a_dup is False
                    assert agg_a.estimated_progress == pytest.approx(66.30)
                    assert rec_a_dup is not None
                    assert rec_a_dup.id == rec_a.id

                    a_pr_count = (
                        await session.execute(
                            select(func.count())
                            .select_from(ProgressRecord)
                            .where(
                                ProgressRecord.project_id == p_id,
                                ProgressRecord.activity_id == act_ai_id,
                            )
                        )
                    ).scalar_one()
                    assert a_pr_count == 1

                    # Before manager approval, unapproved AI estimate MUST NOT update Activity.progress or delay calculations
                    delay_a_pending = await assess_activity_delay(
                        session, p_id, act_ai_id, pm_user, evaluation_date=date(2026, 3, 11)
                    )
                    assert delay_a_pending.actual_progress == pytest.approx(0.0)
                    assert delay_a_pending.status.value == "delayed"

                    # Once manager approves the AI estimate, it becomes authoritative for delay calculation
                    from app.schemas.progress import ProgressApprovalStatus, ProgressReviewRequest
                    from app.services.progress_service import review_ai_progress_estimate

                    await review_ai_progress_estimate(
                        session,
                        p_id,
                        act_ai_id,
                        rec_a.id,
                        pm_user,
                        ProgressReviewRequest(decision=ProgressApprovalStatus.APPROVED),
                    )
                    delay_a = await assess_activity_delay(
                        session, p_id, act_ai_id, pm_user, evaluation_date=date(2026, 3, 11)
                    )
                    assert delay_a.actual_progress == pytest.approx(66.30)
                    assert delay_a.status.value == "on_track"

                    # Activity B: execute=true automatically created AI estimate (66.30%); duplicate call returns existing
                    rec_b = (
                        await session.execute(
                            select(ProgressRecord).where(
                                ProgressRecord.analysis_job_id == job_b_resp.json()["id"],
                                ProgressRecord.source == ProgressSource.AI_ESTIMATE.value,
                            )
                        )
                    ).scalar_one_or_none()
                    assert rec_b is not None
                    assert rec_b.evidence_id == ev_b.json()["id"]
                    assert rec_b.progress_percentage == pytest.approx(66.30)

                    agg_b, rec_b_dup, created_b_dup = await aggregate_and_persist_ai_progress(session, ar_b.id)
                    assert created_b_dup is False
                    assert agg_b.estimated_progress == pytest.approx(66.30)
                    assert rec_b_dup is not None
                    assert rec_b_dup.id == rec_b.id

                    # Then manager confirms 20.0% (with RAG disabled to test resilience)
                    active_emb[0] = DisabledEmbeddingProvider(reason="RAG offline.")
                    manual_b = await confirm_activity_progress(
                        session,
                        p_id,
                        act_mgr_id,
                        pm_user,
                        ManualProgressConfirmRequest(
                            progress_percentage=20.0,
                            notes="Manager audit confirmed only 20%.",
                        ),
                    )
                    assert manual_b.source == ProgressSource.MANUAL_CONFIRMATION.value

                    # Both historical records preserved in ProgressRecord history
                    b_history = (
                        await session.execute(
                            select(ProgressRecord)
                            .where(
                                ProgressRecord.project_id == p_id,
                                ProgressRecord.activity_id == act_mgr_id,
                            )
                            .order_by(ProgressRecord.id.asc())
                        )
                    ).scalars().all()
                    assert len(b_history) == 2
                    assert b_history[0].source == ProgressSource.AI_ESTIMATE.value
                    assert b_history[0].id == rec_b.id
                    assert b_history[1].source == ProgressSource.MANUAL_CONFIRMATION.value
                    assert b_history[1].id == manual_b.id

                    # Delay detection on Activity B MUST give precedence to manager-confirmed 20% over AI 66.30%
                    delay_b = await assess_activity_delay(
                        session, p_id, act_mgr_id, pm_user, evaluation_date=date(2026, 3, 11)
                    )
                    assert delay_b.actual_progress == pytest.approx(20.0)
                    assert delay_b.expected_progress == pytest.approx(50.0)
                    assert delay_b.progress_gap == pytest.approx(30.0)
                    assert delay_b.status.value == "delayed"

                    # RAG indexed Activity A's ai_estimate and approved manual_confirmation when embedding was online
                    rag_pr_a = (
                        await session.execute(
                            select(func.count())
                            .select_from(RagDocument)
                            .where(
                                RagDocument.project_id == p_id,
                                RagDocument.activity_id == act_ai_id,
                                RagDocument.source_type == "progress_record",
                            )
                        )
                    ).scalar_one()
                    assert rag_pr_a == 2

                # Insufficient-coverage observation on Activity A creates ZERO ProgressRecords
                current_vision[0] = MockVisionProvider(canned_data=insufficient_payload)
                ev_insuff = await client.post(
                    f"/api/projects/{p_id}/evidence",
                    headers={"Authorization": f"Bearer {eng_token}"},
                    data={
                        "activity_id": str(act_ai_id),
                        "captured_at": "2026-03-12T09:00:00Z",
                        "latitude": "28.6139",
                        "longitude": "77.2090",
                        "gps_accuracy_meters": "10.0",
                    },
                    files={"file": ("single_col.jpg", _make_jpeg_bytes(), "image/jpeg")},
                )
                assert ev_insuff.status_code == 201
                assert (
                    await client.post(
                        f"/api/projects/{p_id}/evidence/{ev_insuff.json()['id']}/analysis?execute=true",
                        headers={"Authorization": f"Bearer {eng_token}"},
                    )
                ).status_code == 201

                async with AsyncSessionLocal() as session:
                    ar_insuff = (
                        await session.execute(
                            select(AnalysisResult)
                            .where(AnalysisResult.project_id == p_id)
                            .order_by(AnalysisResult.id.desc())
                            .limit(1)
                        )
                    ).scalar_one()

                    insuff_agg, insuff_rec, insuff_created = await aggregate_and_persist_ai_progress(
                        session, ar_insuff.id
                    )
                    assert insuff_agg.status == AggregationStatus.INSUFFICIENT_EVIDENCE
                    assert insuff_agg.estimated_progress is None
                    assert insuff_rec is None
                    assert insuff_created is False
                    # Component-level estimate for Columns=95% still preserved!
                    col_est = next(
                        c
                        for c in insuff_agg.component_estimates
                        if c.component_type == ConstructionComponentType.COLUMNS
                    )
                    assert col_est.estimated_progress == pytest.approx(95.0)
        finally:
            app.dependency_overrides.clear()
            await _cleanup_users(pm_name, eng_name)
            await engine.dispose()

    asyncio.run(run())
