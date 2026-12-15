import asyncio
from datetime import date
import hashlib
import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import settings
from app.db.database import AsyncSessionLocal, engine
from app.models.activity import Activity
from app.models.delay_assessment import DelayAssessment
from app.models.delay_explanation import DelayExplanation
from app.models.project import Project
from app.models.rag_document import RagDocument
from app.models.user import User


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


def _make_vector(dim: int | None = None, fill: float = 0.01) -> list[float]:
    size = settings.EMBEDDING_DIMENSION if dim is None else dim
    return [fill for _ in range(size)]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


async def _create_seed_hierarchy(session, suffix: str):
    user = User(
        username=f"rag_user_{suffix}",
        email=f"rag_user_{suffix}@example.com",
        password_hash="hashed_pw",
        role="project_manager",
    )
    session.add(user)
    await session.flush()

    p1 = Project(
        name=f"RAG Project 1 {suffix}",
        planned_start_date=date(2026, 1, 1),
        planned_end_date=date(2026, 12, 31),
        created_by_id=user.id,
    )
    p2 = Project(
        name=f"RAG Project 2 {suffix}",
        planned_start_date=date(2026, 1, 1),
        planned_end_date=date(2026, 12, 31),
        created_by_id=user.id,
    )
    session.add_all([p1, p2])
    await session.flush()

    a1 = Activity(
        project_id=p1.id,
        name="Excavation",
        planned_start_date=date(2026, 2, 1),
        planned_end_date=date(2026, 2, 20),
    )
    a2 = Activity(
        project_id=p2.id,
        name="Piling",
        planned_start_date=date(2026, 2, 1),
        planned_end_date=date(2026, 2, 20),
    )
    session.add_all([a1, a2])
    await session.flush()

    da1 = DelayAssessment(
        project_id=p1.id,
        activity_id=a1.id,
        variance_days=4,
        status="delayed",
        explanation="Deterministic lag detected.",
    )
    da2 = DelayAssessment(
        project_id=p2.id,
        activity_id=a2.id,
        variance_days=0,
        status="on_track",
        explanation="On schedule.",
    )
    session.add_all([da1, da2])
    await session.commit()
    return user, p1, p2, a1, a2, da1, da2


def test_rag_document_creation_vector_query_and_constraints():
    """Verify RagDocument creation, pgvector dimension/distance, unique constraint, and FKs."""
    suffix = _unique_suffix()
    username = f"rag_user_{suffix}"

    async def run():
        try:
            async with AsyncSessionLocal() as session:
                _, p1, p2, a1, a2, _, _ = await _create_seed_hierarchy(session, suffix)
                p1_id, p2_id = p1.id, p2.id
                a1_id, a2_id = a1.id, a2.id

                # 1. Activity-scoped RagDocument and project-wide (activity_id=None) RagDocument
                act_text = "Activity Excavation planned 2026-02-01 to 2026-02-20."
                proj_text = "Project overview milestone schedule."
                doc_act = RagDocument(
                    project_id=p1_id,
                    activity_id=a1_id,
                    source_type="activity",
                    source_id=a1_id,
                    content=act_text,
                    content_hash=hashlib.sha256(act_text.encode()).hexdigest(),
                    embedding=_make_vector(fill=0.05),
                )
                doc_proj = RagDocument(
                    project_id=p1_id,
                    activity_id=None,
                    source_type="project",
                    source_id=p1_id,
                    content=proj_text,
                    content_hash=hashlib.sha256(proj_text.encode()).hexdigest(),
                    embedding=_make_vector(fill=0.10),
                )
                session.add_all([doc_act, doc_proj])
                await session.commit()

                # Verify vector round-trip & pgvector cosine distance query via asyncpg
                nearest = (
                    await session.execute(
                        select(RagDocument)
                        .where(RagDocument.project_id == p1_id)
                        .order_by(RagDocument.embedding.cosine_distance(_make_vector(fill=0.05)))
                    )
                ).scalars().all()
                assert len(nearest) == 2
                assert len(nearest[0].embedding) == settings.EMBEDDING_DIMENSION

                # 2. Wrong embedding dimension rejected by pgvector Vector(768)
                session.add(
                    RagDocument(
                        project_id=p1_id,
                        activity_id=None,
                        source_type="milestone",
                        source_id=999,
                        content="Bad vector dim",
                        content_hash="abc",
                        embedding=[0.1, 0.2, 0.3],
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected DBAPIError for wrong embedding dimension")
                except DBAPIError:
                    await session.rollback()

                # 3. Duplicate (project_id, source_type, source_id) rejected
                session.add(
                    RagDocument(
                        project_id=p1_id,
                        activity_id=a1_id,
                        source_type="activity",
                        source_id=a1_id,
                        content="Duplicate source",
                        content_hash="def",
                        embedding=_make_vector(),
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected IntegrityError for duplicate project source")
                except IntegrityError:
                    await session.rollback()

                # 4. Cross-project activity reference rejected by composite FK
                session.add(
                    RagDocument(
                        project_id=p1_id,
                        activity_id=a2_id,
                        source_type="activity",
                        source_id=a2_id,
                        content="Cross-project activity reference",
                        content_hash="ghi",
                        embedding=_make_vector(),
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected IntegrityError for cross-project activity_id")
                except IntegrityError:
                    await session.rollback()

                # 5. Deleting activity a1 cascades only activity-scoped RagDocument, keeps project-wide
                a1_obj = await session.get(Activity, a1_id)
                await session.delete(a1_obj)
                await session.commit()

                remaining_docs = (
                    await session.execute(
                        select(RagDocument).where(RagDocument.project_id == p1_id)
                    )
                ).scalars().all()
                assert len(remaining_docs) == 1
                assert remaining_docs[0].activity_id is None
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_delay_explanation_creation_constraints_and_cascades():
    """Verify DelayExplanation creation, JSONB fields, status checks, FKs, and cascades."""
    suffix = _unique_suffix()
    username = f"rag_user_{suffix}"

    async def run():
        try:
            async with AsyncSessionLocal() as session:
                _, p1, p2, _, _, da1, da2 = await _create_seed_hierarchy(session, suffix)
                p1_id, p2_id = p1.id, p2.id
                da1_id, da2_id = da1.id, da2.id
                da1_activity_id = da1.activity_id

                # 1. Valid completed and failed explanations
                exp_ok = DelayExplanation(
                    delay_assessment_id=da1_id,
                    project_id=p1_id,
                    summary_explanation="Excavation is 4 days behind schedule.",
                    contributing_factors=["Latest progress is 20% vs 50% expected."],
                    missing_information=["No GPS-verified photo in the past 5 days."],
                    suggested_actions=["Review crew allocation for excavation."],
                    retrieved_sources=[{"source_type": "activity", "source_id": da1_activity_id}],
                    provider_name="gemini",
                    model_name="gemini-2.5-flash",
                    prompt_version="v1",
                    status="completed",
                    error_message=None,
                )
                exp_fail = DelayExplanation(
                    delay_assessment_id=da1_id,
                    project_id=p1_id,
                    summary_explanation=None,
                    provider_name="gemini",
                    model_name="gemini-2.5-flash",
                    prompt_version="v1",
                    status="failed",
                    error_message="LLM request timed out.",
                )
                session.add_all([exp_ok, exp_fail])
                await session.commit()
                await session.refresh(exp_ok)
                await session.refresh(exp_fail)
                assert exp_ok.contributing_factors == ["Latest progress is 20% vs 50% expected."]
                assert exp_fail.contributing_factors == []

                # 2. Invalid status rejected by check constraint
                session.add(
                    DelayExplanation(
                        delay_assessment_id=da1_id,
                        project_id=p1_id,
                        provider_name="gemini",
                        model_name="gemini-2.5-flash",
                        status="pending",
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected IntegrityError for invalid explanation status")
                except IntegrityError:
                    await session.rollback()

                # 3. Cross-project assessment reference rejected by composite FK
                session.add(
                    DelayExplanation(
                        delay_assessment_id=da2_id,
                        project_id=p1_id,
                        provider_name="gemini",
                        model_name="gemini-2.5-flash",
                        status="completed",
                        summary_explanation="Cross project test",
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected IntegrityError for cross-project assessment_id")
                except IntegrityError:
                    await session.rollback()

                # 4. Deleting DelayAssessment da1 cascades to its DelayExplanation rows
                da1_obj = await session.get(DelayAssessment, da1_id)
                await session.delete(da1_obj)
                await session.commit()

                remaining = (
                    await session.execute(
                        select(DelayExplanation).where(DelayExplanation.project_id == p1_id)
                    )
                ).scalars().all()
                assert remaining == []

                # 5. Deleting Project p2 cascades to its RagDocuments/DelayExplanations
                session.add(
                    DelayExplanation(
                        delay_assessment_id=da2_id,
                        project_id=p2_id,
                        provider_name="gemini",
                        model_name="gemini-2.5-flash",
                        status="completed",
                        summary_explanation="On track summary",
                    )
                )
                await session.commit()

                p2_obj = await session.get(Project, p2_id)
                await session.delete(p2_obj)
                await session.commit()

                p2_explanations = (
                    await session.execute(
                        select(DelayExplanation).where(DelayExplanation.project_id == p2_id)
                    )
                ).scalars().all()
                assert p2_explanations == []
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())
