import asyncio
from datetime import date, datetime, timezone
import uuid

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.db.database import AsyncSessionLocal, engine
from app.models.activity import Activity
from app.models.analysis_job import AnalysisJob
from app.models.analysis_result import AnalysisResult
from app.models.evidence import Evidence
from app.models.progress_record import ProgressRecord
from app.models.project import Project
from app.models.user import User, UserRole
from app.services.analysis_service import VISION_ANALYSIS_TYPE
from app.services.progress_aggregation_service import aggregate_and_persist_ai_progress
from app.services.progress_service import (
    _is_duplicate_ai_job_error,
    create_ai_progress_record,
)
from app.services import progress_service as progress_service_mod, rag_indexing_service


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


def _rich_vision_result_payload(job_id: int, evidence_id: int) -> dict:
    return {
        "analysis_job_id": job_id,
        "evidence_id": evidence_id,
        "provider_name": "mock",
        "model_name": "mock-vision",
        "media_type": "photo",
        "scene_description": "Full RCC superstructure frame visible.",
        "observed_stage": "superstructure",
        "components": [
            {
                "component_type": "Foundations",
                "assessable": True,
                "visual_observation": "Foundation cured and finished.",
                "confidence": 0.90,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Columns",
                "assessable": True,
                "visual_observation": "Columns poured and cured.",
                "confidence": 0.88,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Beams",
                "assessable": True,
                "visual_observation": "Beam formwork erected.",
                "confidence": 0.85,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Slabs",
                "assessable": True,
                "visual_observation": "Slab formwork in place.",
                "confidence": 0.84,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
            {
                "component_type": "Brickwork",
                "assessable": True,
                "visual_observation": "Partial brickwork ongoing.",
                "confidence": 0.80,
                "evidence_refs": ["image_001"],
                "visibility_limitations": [],
            },
        ],
        "visibility_limitations": [],
        "missing_visual_evidence": ["Plastering and finishing"],
        "overall_confidence": 0.85,
        "cannot_assess_reason": None,
        "evidence_refs": ["image_001"],
        "frame_timestamps_seconds": [None],
    }


def test_postgres_partial_unique_index_concurrency_and_error_discrimination(
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify PostgreSQL partial unique index, real asyncio.gather concurrency, nullable/manual exceptions, and IntegrityError filtering."""
    suffix = _unique_suffix()
    pm_name = f"pu_pm_{suffix}"
    eng_name = f"pu_eng_{suffix}"

    async def noop_rag(*args, **kwargs):
        return None

    # Keep concurrency assertions isolated from external embedding calls
    monkeypatch.setattr(rag_indexing_service, "sync_project_rag_safely", noop_rag)
    monkeypatch.setattr(progress_service_mod, "sync_project_rag_safely", noop_rag)

    async def run():
        try:
            # Verify the partial unique index and exact predicate exist in PostgreSQL
            async with AsyncSessionLocal() as session:
                idx_row = (
                    await session.execute(
                        text(
                            "SELECT indexname, indexdef FROM pg_indexes "
                            "WHERE tablename = :tbl AND indexname = :idx"
                        ),
                        {
                            "tbl": "progress_records",
                            "idx": "uq_progress_records_ai_estimate_job",
                        },
                    )
                ).fetchone()
                assert idx_row is not None
                indexdef = idx_row[1]
                assert "CREATE UNIQUE INDEX uq_progress_records_ai_estimate_job" in indexdef
                assert "ai_estimate" in indexdef
                assert "analysis_job_id IS NOT NULL" in indexdef

                pm = User(
                    username=pm_name,
                    email=f"{pm_name}@example.com",
                    password_hash="hashed_pw",
                    role=UserRole.PROJECT_MANAGER.value,
                )
                eng = User(
                    username=eng_name,
                    email=f"{eng_name}@example.com",
                    password_hash="hashed_pw",
                    role=UserRole.SITE_ENGINEER.value,
                )
                session.add_all([pm, eng])
                await session.flush()

                proj = Project(
                    name=f"Uniqueness Site {suffix}",
                    planned_start_date=date(2026, 1, 1),
                    planned_end_date=date(2026, 12, 31),
                    created_by_id=pm.id,
                )
                session.add(proj)
                await session.flush()

                act = Activity(
                    project_id=proj.id,
                    name="RCC Structure",
                    planned_start_date=date(2026, 2, 1),
                    planned_end_date=date(2026, 5, 1),
                )
                session.add(act)
                await session.flush()

                ev1 = Evidence(
                    project_id=proj.id,
                    activity_id=act.id,
                    uploaded_by_id=eng.id,
                    file_path=f"{proj.id}/ev1_{suffix}.jpg",
                    original_filename="ev1.jpg",
                    media_type="photo",
                    mime_type="image/jpeg",
                    file_size=1024,
                    captured_at=datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc),
                )
                ev2 = Evidence(
                    project_id=proj.id,
                    activity_id=act.id,
                    uploaded_by_id=eng.id,
                    file_path=f"{proj.id}/ev2_{suffix}.jpg",
                    original_filename="ev2.jpg",
                    media_type="photo",
                    mime_type="image/jpeg",
                    file_size=1024,
                    captured_at=datetime(2026, 2, 11, 9, 0, tzinfo=timezone.utc),
                )
                ev3 = Evidence(
                    project_id=proj.id,
                    activity_id=act.id,
                    uploaded_by_id=eng.id,
                    file_path=f"{proj.id}/ev3_{suffix}.jpg",
                    original_filename="ev3.jpg",
                    media_type="photo",
                    mime_type="image/jpeg",
                    file_size=1024,
                    captured_at=datetime(2026, 2, 12, 9, 0, tzinfo=timezone.utc),
                )
                ev4 = Evidence(
                    project_id=proj.id,
                    activity_id=act.id,
                    uploaded_by_id=eng.id,
                    file_path=f"{proj.id}/ev4_{suffix}.jpg",
                    original_filename="ev4.jpg",
                    media_type="photo",
                    mime_type="image/jpeg",
                    file_size=1024,
                    captured_at=datetime(2026, 2, 13, 9, 0, tzinfo=timezone.utc),
                )
                session.add_all([ev1, ev2, ev3, ev4])
                await session.flush()

                job1 = AnalysisJob(
                    evidence_id=ev1.id,
                    project_id=proj.id,
                    activity_id=act.id,
                    requested_by_id=eng.id,
                    status="completed",
                    provider_name="mock",
                )
                job2 = AnalysisJob(
                    evidence_id=ev2.id,
                    project_id=proj.id,
                    activity_id=act.id,
                    requested_by_id=eng.id,
                    status="completed",
                    provider_name="mock",
                )
                job3 = AnalysisJob(
                    evidence_id=ev3.id,
                    project_id=proj.id,
                    activity_id=act.id,
                    requested_by_id=eng.id,
                    status="completed",
                    provider_name="mock",
                )
                job4 = AnalysisJob(
                    evidence_id=ev4.id,
                    project_id=proj.id,
                    activity_id=act.id,
                    requested_by_id=eng.id,
                    status="completed",
                    provider_name="mock",
                )
                session.add_all([job1, job2, job3, job4])
                await session.flush()

                ar4 = AnalysisResult(
                    project_id=proj.id,
                    activity_id=act.id,
                    analysis_type=VISION_ANALYSIS_TYPE,
                    confidence=0.85,
                    model_version="mock:mock-vision",
                    result=_rich_vision_result_payload(job4.id, ev4.id),
                )
                session.add(ar4)
                await session.commit()

                p_id = proj.id
                act_id = act.id
                pm_id = pm.id
                eng_id = eng.id
                ev4_id = ev4.id
                job1_id = job1.id
                job2_id = job2.id
                job3_id = job3.id
                job4_id = job4.id
                ar4_id = ar4.id

            # 1, 2, 3. Two concurrent attempts in separate sessions for the SAME AnalysisJob (direct create_ai_progress_record)
            async def call_create_ai(target_job_id: int, pct: float) -> ProgressRecord:
                async with AsyncSessionLocal() as s:
                    return await create_ai_progress_record(
                        db=s,
                        analysis_job_id=target_job_id,
                        progress_percentage=pct,
                        confidence_score=0.85,
                        notes=f"Concurrent attempt {pct}",
                    )

            rec1, rec2 = await asyncio.gather(
                call_create_ai(job1_id, 52.0),
                call_create_ai(job1_id, 52.0),
            )
            assert rec1.id == rec2.id
            assert rec1.analysis_job_id == job1_id
            assert rec1.source == "ai_estimate"

            async with AsyncSessionLocal() as session:
                cnt_job1 = (
                    await session.execute(
                        select(func.count())
                        .select_from(ProgressRecord)
                        .where(
                            ProgressRecord.analysis_job_id == job1_id,
                            ProgressRecord.source == "ai_estimate",
                        )
                    )
                ).scalar_one()
                assert cnt_job1 == 1

            # Also verify concurrent aggregate_and_persist_ai_progress calls for the SAME AnalysisResult/Job
            async def call_aggregate_ai(target_ar_id: int):
                async with AsyncSessionLocal() as s:
                    return await aggregate_and_persist_ai_progress(s, target_ar_id)

            (_, agg_r1, created1), (_, agg_r2, created2) = await asyncio.gather(
                call_aggregate_ai(ar4_id),
                call_aggregate_ai(ar4_id),
            )
            assert agg_r1 is not None and agg_r2 is not None
            assert agg_r1.id == agg_r2.id
            assert sorted([created1, created2]) == [False, True]

            async with AsyncSessionLocal() as session:
                cnt_job4 = (
                    await session.execute(
                        select(func.count())
                        .select_from(ProgressRecord)
                        .where(
                            ProgressRecord.analysis_job_id == job4_id,
                            ProgressRecord.source == "ai_estimate",
                        )
                    )
                ).scalar_one()
                assert cnt_job4 == 1

            # 4. Concurrent attempts for DIFFERENT AnalysisJobs both succeed
            diff_r1, diff_r2 = await asyncio.gather(
                call_create_ai(job2_id, 60.0),
                call_create_ai(job3_id, 65.0),
            )
            assert diff_r1.id != diff_r2.id
            assert diff_r1.analysis_job_id == job2_id
            assert diff_r2.analysis_job_id == job3_id

            # 5 & 6. Multiple manual confirmations AND multiple nullable analysis_job_id AI records remain allowed
            async with AsyncSessionLocal() as session:
                session.add_all(
                    [
                        ProgressRecord(
                            project_id=p_id,
                            activity_id=act_id,
                            recorded_by_id=pm_id,
                            source="manual_confirmation",
                            progress_percentage=70.0,
                            notes="Manual check 1",
                        ),
                        ProgressRecord(
                            project_id=p_id,
                            activity_id=act_id,
                            recorded_by_id=pm_id,
                            source="manual_confirmation",
                            progress_percentage=75.0,
                            notes="Manual check 2",
                        ),
                        ProgressRecord(
                            project_id=p_id,
                            activity_id=act_id,
                            analysis_job_id=None,
                            source="ai_estimate",
                            progress_percentage=40.0,
                            notes="Nullable job AI record 1",
                        ),
                        ProgressRecord(
                            project_id=p_id,
                            activity_id=act_id,
                            analysis_job_id=None,
                            source="ai_estimate",
                            progress_percentage=45.0,
                            notes="Nullable job AI record 2",
                        ),
                    ]
                )
                await session.commit()

                manual_cnt = (
                    await session.execute(
                        select(func.count())
                        .select_from(ProgressRecord)
                        .where(
                            ProgressRecord.activity_id == act_id,
                            ProgressRecord.source == "manual_confirmation",
                        )
                    )
                ).scalar_one()
                assert manual_cnt == 2

                nullable_ai_cnt = (
                    await session.execute(
                        select(func.count())
                        .select_from(ProgressRecord)
                        .where(
                            ProgressRecord.activity_id == act_id,
                            ProgressRecord.source == "ai_estimate",
                            ProgressRecord.analysis_job_id.is_(None),
                        )
                    )
                ).scalar_one()
                assert nullable_ai_cnt == 2

            # 7. Unrelated CheckConstraint and ForeignKey IntegrityErrors are NOT mistaken for duplicates
            async with AsyncSessionLocal() as session:
                # 7a. Real PostgreSQL CheckConstraint IntegrityError (percentage > 100)
                bad_check = ProgressRecord(
                    project_id=p_id,
                    activity_id=act_id,
                    source="manual_confirmation",
                    progress_percentage=150.0,
                )
                session.add(bad_check)
                with pytest.raises(IntegrityError) as check_exc_info:
                    await session.commit()
                await session.rollback()
                assert _is_duplicate_ai_job_error(check_exc_info.value) is False

                # 7b. Real PostgreSQL ForeignKey IntegrityError (cross-project/non-existent activity)
                bad_fk = ProgressRecord(
                    project_id=p_id,
                    activity_id=99999999,
                    source="manual_confirmation",
                    progress_percentage=50.0,
                )
                session.add(bad_fk)
                with pytest.raises(IntegrityError) as fk_exc_info:
                    await session.commit()
                await session.rollback()
                assert _is_duplicate_ai_job_error(fk_exc_info.value) is False

                # 7c. Ensure create_ai_progress_record does NOT swallow unrelated IntegrityError
                job5 = AnalysisJob(
                    evidence_id=ev4_id,
                    project_id=p_id,
                    activity_id=act_id,
                    requested_by_id=eng_id,
                    status="completed",
                    provider_name="mock",
                )
                session.add(job5)
                await session.commit()
                await session.refresh(job5)
                job5_id = job5.id

                with pytest.raises(IntegrityError):
                    async with AsyncSessionLocal() as s_err:
                        # Inject bad evidence_id right before commit so PostgreSQL raises FK IntegrityError (23503)
                        orig_commit = s_err.commit

                        async def commit_with_invalid_fk():
                            pending = [obj for obj in s_err.new if isinstance(obj, ProgressRecord)]
                            for obj in pending:
                                obj.evidence_id = 99999999
                            return await orig_commit()

                        s_err.commit = commit_with_invalid_fk  # type: ignore[method-assign]
                        await create_ai_progress_record(
                            db=s_err,
                            analysis_job_id=job5_id,
                            progress_percentage=55.0,
                            notes="Should raise FK IntegrityError cleanly",
                        )
        finally:
            await _cleanup_users(pm_name, eng_name)
            await engine.dispose()

    asyncio.run(run())
