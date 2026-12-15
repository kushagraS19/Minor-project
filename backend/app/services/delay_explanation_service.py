import re
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.delay_assessment import DelayAssessment
from app.models.delay_explanation import DelayExplanation
from app.models.user import User
from app.schemas.delay_explanation import (
    DelayExplanationStatus,
    LLMDelayExplanationPayload,
)
from app.services.ai_factory import get_embedding_provider, get_llm_provider
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    DisabledLLMProvider,
)
from app.services.delay_explanation_prompt import (
    DELAY_EXPLANATION_RESPONSE_SCHEMA,
    PROMPT_VERSION,
    build_delay_explanation_prompts,
    build_rag_retrieval_query,
)
from app.services.delay_service import DelayAssessmentNotFoundError
from app.services.rag_indexing_service import RagEmbeddingError
from app.services.rag_retrieval_service import (
    DEFAULT_TOP_K,
    InvalidRetrievalQueryError,
    RetrievedRagChunk,
    retrieve_relevant_documents,
)
from app.services.schedule_service import _verify_project_owner, _verify_project_read_access

_SECRET_PATTERN = re.compile(r"(AIza[0-9A-Za-z\-_]{10,}|https?://\S+|x-goog-api-key)", re.IGNORECASE)


class DelayExplanationNotFoundError(Exception):
    """Raised when no delay explanation exists for the specified assessment."""


def _sanitize_error_message(message: str | None) -> str:
    """Strip secrets, URLs, and multi-line internals from persisted error messages."""
    fallback = "Explanation generation failed due to an AI provider error."
    if not message:
        return fallback
    cleaned = " ".join(message.replace("\x00", "").split())
    if not cleaned or _SECRET_PATTERN.search(cleaned):
        return fallback
    return cleaned[:500]


def _serialize_retrieved_sources(chunks: list[RetrievedRagChunk]) -> list[dict[str, Any]]:
    """Extract safe source traceability metadata from retrieved RAG chunks."""
    return [
        {
            "source_type": chunk.source_type,
            "source_id": chunk.source_id,
            "project_id": chunk.project_id,
            "activity_id": chunk.activity_id,
            "distance": round(chunk.distance, 6),
            "similarity": chunk.similarity,
        }
        for chunk in chunks
    ]


async def _get_assessment_in_project(
    db: AsyncSession,
    project_id: int,
    assessment_id: int,
) -> DelayAssessment:
    result = await db.execute(
        select(DelayAssessment).where(
            DelayAssessment.id == assessment_id,
            DelayAssessment.project_id == project_id,
        )
    )
    assessment = result.scalar_one_or_none()
    if assessment is None:
        raise DelayAssessmentNotFoundError("Delay assessment not found in this project.")
    return assessment


async def _persist_explanation(
    db: AsyncSession,
    explanation: DelayExplanation,
) -> DelayExplanation:
    db.add(explanation)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    await db.refresh(explanation)
    return explanation


def _build_failed_record(
    assessment: DelayAssessment,
    provider_name: str,
    model_name: str,
    retrieved_sources: list[dict[str, Any]],
    error_message: str | None,
) -> DelayExplanation:
    return DelayExplanation(
        delay_assessment_id=assessment.id,
        project_id=assessment.project_id,
        summary_explanation=None,
        contributing_factors=[],
        missing_information=[],
        suggested_actions=[],
        retrieved_sources=retrieved_sources,
        provider_name=provider_name,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        status=DelayExplanationStatus.FAILED.value,
        error_message=_sanitize_error_message(error_message),
    )


async def generate_delay_explanation(
    db: AsyncSession,
    project_id: int,
    assessment_id: int,
    user: User,
    top_k: int = DEFAULT_TOP_K,
    regenerate: bool = False,
    llm_provider: BaseLLMProvider | None = None,
    embedding_provider: BaseEmbeddingProvider | None = None,
) -> tuple[DelayExplanation, bool]:
    """Generate and persist a RAG-grounded LLM explanation for a deterministic assessment.

    Returns a tuple of (DelayExplanation, created_new_record). When a completed
    explanation already exists and regenerate=False, the existing completed record
    is returned without triggering another LLM call.
    """
    project = await _verify_project_owner(db, project_id, user)
    assessment = await _get_assessment_in_project(db, project_id, assessment_id)

    if not regenerate:
        existing_completed = (
            await db.execute(
                select(DelayExplanation)
                .where(
                    DelayExplanation.delay_assessment_id == assessment.id,
                    DelayExplanation.project_id == project_id,
                    DelayExplanation.status == DelayExplanationStatus.COMPLETED.value,
                )
                .order_by(DelayExplanation.generated_at.desc(), DelayExplanation.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing_completed is not None:
            return existing_completed, False

    activity = (
        await db.execute(
            select(Activity).where(
                Activity.id == assessment.activity_id,
                Activity.project_id == project_id,
            )
        )
    ).scalar_one_or_none()

    active_llm = llm_provider or get_llm_provider()
    active_embedding = embedding_provider or get_embedding_provider()

    if isinstance(active_llm, DisabledLLMProvider):
        failed = _build_failed_record(
            assessment=assessment,
            provider_name=active_llm.name,
            model_name=active_llm.model_name,
            retrieved_sources=[],
            error_message=active_llm.reason,
        )
        return await _persist_explanation(db, failed), True

    retrieval_query = build_rag_retrieval_query(
        assessment=assessment,
        activity=activity,
        project=project,
    )

    try:
        retrieved_chunks = await retrieve_relevant_documents(
            db=db,
            project_id=project_id,
            query=retrieval_query,
            activity_id=assessment.activity_id,
            top_k=top_k,
            embedding_provider=active_embedding,
        )
    except (RagEmbeddingError, InvalidRetrievalQueryError) as exc:
        failed = _build_failed_record(
            assessment=assessment,
            provider_name=active_embedding.name,
            model_name=active_embedding.model_name,
            retrieved_sources=[],
            error_message=str(exc),
        )
        return await _persist_explanation(db, failed), True

    retrieved_sources = _serialize_retrieved_sources(retrieved_chunks)
    system_prompt, user_prompt = build_delay_explanation_prompts(
        assessment=assessment,
        retrieved_chunks=retrieved_chunks,
        activity=activity,
        project=project,
    )

    try:
        llm_response = await active_llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=DELAY_EXPLANATION_RESPONSE_SCHEMA,
        )
    except Exception:
        failed = _build_failed_record(
            assessment=assessment,
            provider_name=active_llm.name,
            model_name=active_llm.model_name,
            retrieved_sources=retrieved_sources,
            error_message="LLM provider call failed unexpectedly.",
        )
        return await _persist_explanation(db, failed), True

    if (
        not llm_response.success
        or llm_response.provider_name == "disabled"
        or not isinstance(llm_response.data, dict)
    ):
        failed = _build_failed_record(
            assessment=assessment,
            provider_name=llm_response.provider_name,
            model_name=llm_response.model_name,
            retrieved_sources=retrieved_sources,
            error_message=llm_response.error_message
            or "LLM provider did not return a valid structured response.",
        )
        return await _persist_explanation(db, failed), True

    try:
        payload = LLMDelayExplanationPayload.model_validate(llm_response.data)
    except ValidationError:
        failed = _build_failed_record(
            assessment=assessment,
            provider_name=llm_response.provider_name,
            model_name=llm_response.model_name,
            retrieved_sources=retrieved_sources,
            error_message="LLM provider returned invalid or incomplete structured explanation data.",
        )
        return await _persist_explanation(db, failed), True

    explanation = DelayExplanation(
        delay_assessment_id=assessment.id,
        project_id=project_id,
        summary_explanation=payload.summary_explanation,
        contributing_factors=payload.contributing_factors,
        missing_information=payload.missing_information,
        suggested_actions=payload.suggested_actions,
        retrieved_sources=retrieved_sources,
        provider_name=llm_response.provider_name,
        model_name=llm_response.model_name,
        prompt_version=PROMPT_VERSION,
        status=DelayExplanationStatus.COMPLETED.value,
        error_message=None,
    )
    return await _persist_explanation(db, explanation), True


async def get_delay_explanation(
    db: AsyncSession,
    project_id: int,
    assessment_id: int,
    user: User,
) -> DelayExplanation:
    """Return the latest stored delay explanation for an assessment inside an accessible project."""
    await _verify_project_read_access(db, project_id, user)
    await _get_assessment_in_project(db, project_id, assessment_id)

    result = await db.execute(
        select(DelayExplanation)
        .where(
            DelayExplanation.delay_assessment_id == assessment_id,
            DelayExplanation.project_id == project_id,
        )
        .order_by(DelayExplanation.generated_at.desc(), DelayExplanation.id.desc())
        .limit(1)
    )
    explanation = result.scalar_one_or_none()
    if explanation is None:
        raise DelayExplanationNotFoundError(
            "No delay explanation found for this delay assessment."
        )
    return explanation
