import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.project_chat import ProjectChatConversation, ProjectChatMessage
from app.models.rag_document import RagDocument
from app.models.user import User
from app.schemas.project_chat import (
    CHAT_DEFAULT_TOP_K,
    ChatSenderRole,
    LLMProjectChatPayload,
)
from app.services.ai_factory import get_embedding_provider, get_llm_provider
from app.services.ai_providers import (
    BaseEmbeddingProvider,
    BaseLLMProvider,
    DisabledEmbeddingProvider,
    DisabledLLMProvider,
)
from app.services.delay_explanation_service import (
    _sanitize_error_message,
    _serialize_retrieved_sources,
)
from app.services.project_chat_prompt import (
    CHAT_PROMPT_VERSION,
    PROJECT_CHAT_RESPONSE_SCHEMA,
    build_chat_retrieval_query,
    build_project_chat_prompts,
)
from app.services.rag_indexing_service import (
    EmbeddingProviderUnavailableError,
    RagEmbeddingError,
)
from app.services.rag_retrieval_service import (
    InvalidRetrievalQueryError,
    RetrievedRagChunk,
    retrieve_relevant_documents,
)
from app.services.schedule_service import ActivityNotFoundError, _verify_project_owner

DEFAULT_CONVERSATION_TITLE = "New Project Conversation"
MAX_HISTORY_TURNS = 6

logger = logging.getLogger(__name__)


class ProjectChatConversationNotFoundError(Exception):
    """Raised when a chat conversation does not exist for this manager and project."""


class ChatProviderUnavailableError(Exception):
    """Raised when required LLM or embedding services are unconfigured/unavailable."""


class ChatGenerationError(Exception):
    """Raised when upstream AI generation or validation fails."""


def _derive_conversation_title(question: str) -> str:
    cleaned = " ".join(question.split())
    if len(cleaned) <= 80:
        return cleaned
    return f"{cleaned[:77]}..."


def _filter_verified_citations(
    payload: LLMProjectChatPayload,
    retrieved_chunks: list[RetrievedRagChunk],
) -> list[dict[str, Any]]:
    """Keep only cited (source_type, source_id) entries present in retrieved project chunks."""
    chunk_lookup = {(chunk.source_type, chunk.source_id): chunk for chunk in retrieved_chunks}
    verified_chunks: list[RetrievedRagChunk] = []
    seen: set[tuple[str, int]] = set()

    for cited in payload.cited_sources:
        key = (cited.source_type.strip(), cited.source_id)
        if key in chunk_lookup and key not in seen:
            seen.add(key)
            verified_chunks.append(chunk_lookup[key])

    if verified_chunks:
        return _serialize_retrieved_sources(verified_chunks)
    return _serialize_retrieved_sources(retrieved_chunks)


async def _get_owned_conversation(
    db: AsyncSession,
    project_id: int,
    conversation_id: int,
    user: User,
) -> ProjectChatConversation:
    result = await db.execute(
        select(ProjectChatConversation).where(
            ProjectChatConversation.id == conversation_id,
            ProjectChatConversation.project_id == project_id,
            ProjectChatConversation.created_by_id == user.id,
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        raise ProjectChatConversationNotFoundError(
            "Conversation not found in this project."
        )
    return conversation


async def create_chat_conversation(
    db: AsyncSession,
    project_id: int,
    user: User,
    title: str | None = None,
) -> ProjectChatConversation:
    """Create a project-scoped conversation for the owning project manager."""
    await _verify_project_owner(db, project_id, user)
    conversation = ProjectChatConversation(
        project_id=project_id,
        created_by_id=user.id,
        title=title or DEFAULT_CONVERSATION_TITLE,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation


async def list_chat_conversations(
    db: AsyncSession,
    project_id: int,
    user: User,
) -> list[ProjectChatConversation]:
    """List conversations created by the owning project manager in this project."""
    await _verify_project_owner(db, project_id, user)
    result = await db.execute(
        select(ProjectChatConversation)
        .where(
            ProjectChatConversation.project_id == project_id,
            ProjectChatConversation.created_by_id == user.id,
        )
        .order_by(
            ProjectChatConversation.updated_at.desc(),
            ProjectChatConversation.id.desc(),
        )
    )
    return list(result.scalars().all())


async def get_chat_conversation_with_messages(
    db: AsyncSession,
    project_id: int,
    conversation_id: int,
    user: User,
) -> tuple[ProjectChatConversation, list[ProjectChatMessage]]:
    """Fetch a project-scoped conversation and its chronological messages."""
    await _verify_project_owner(db, project_id, user)
    conversation = await _get_owned_conversation(db, project_id, conversation_id, user)
    messages_result = await db.execute(
        select(ProjectChatMessage)
        .where(
            ProjectChatMessage.conversation_id == conversation.id,
            ProjectChatMessage.project_id == project_id,
        )
        .order_by(ProjectChatMessage.created_at.asc(), ProjectChatMessage.id.asc())
    )
    return conversation, list(messages_result.scalars().all())


async def send_project_chat_message(
    db: AsyncSession,
    project_id: int,
    conversation_id: int,
    user: User,
    message: str,
    activity_id: int | None = None,
    top_k: int = CHAT_DEFAULT_TOP_K,
    llm_provider: BaseLLMProvider | None = None,
    embedding_provider: BaseEmbeddingProvider | None = None,
) -> tuple[ProjectChatConversation, ProjectChatMessage, ProjectChatMessage]:
    """Retrieve project-scoped RAG context, generate a grounded answer, and persist both turns."""
    project = await _verify_project_owner(db, project_id, user)
    conversation = await _get_owned_conversation(db, project_id, conversation_id, user)

    activity: Activity | None = None
    if activity_id is not None:
        activity = (
            await db.execute(
                select(Activity).where(
                    Activity.id == activity_id,
                    Activity.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if activity is None:
            raise ActivityNotFoundError("Activity not found in this project.")

    history_rows = (
        await db.execute(
            select(ProjectChatMessage)
            .where(
                ProjectChatMessage.conversation_id == conversation.id,
                ProjectChatMessage.project_id == project_id,
            )
            .order_by(ProjectChatMessage.id.desc())
            .limit(MAX_HISTORY_TURNS)
        )
    ).scalars().all()
    recent_history = list(reversed(history_rows))

    indexed_count = (
        await db.execute(
            select(func.count(RagDocument.id)).where(RagDocument.project_id == project_id)
        )
    ).scalar_one()

    if indexed_count == 0:
        answer_text = (
            "No indexed project records were found for this project yet. "
            "Synchronize project documents or add project schedules, progress, evidence, or delay records before asking questions."
        )
        supporting_records: list[dict[str, Any]] = []
        missing_info = [
            "No indexed project records exist in the RAG index for this project."
        ]
        provider_name = "system"
        model_name = "grounded-fallback"
        prompt_version = CHAT_PROMPT_VERSION
    else:
        active_llm = llm_provider or get_llm_provider()
        active_embedding = embedding_provider or get_embedding_provider()

        if isinstance(active_llm, DisabledLLMProvider):
            raise ChatProviderUnavailableError(_sanitize_error_message(active_llm.reason))
        if isinstance(active_embedding, DisabledEmbeddingProvider):
            raise ChatProviderUnavailableError(
                _sanitize_error_message(active_embedding.reason)
            )

        retrieval_query = build_chat_retrieval_query(
            question=message,
            project=project,
            activity=activity,
        )
        try:
            retrieved_chunks = await retrieve_relevant_documents(
                db=db,
                project_id=project_id,
                query=retrieval_query,
                activity_id=activity_id,
                top_k=top_k,
                embedding_provider=active_embedding,
            )
        except EmbeddingProviderUnavailableError as exc:
            msg = _sanitize_error_message(str(exc))
            logger.warning("Chat embedding unavailable (project_id=%s): %s", project_id, msg)
            raise ChatProviderUnavailableError(msg) from exc
        except RagEmbeddingError as exc:
            msg = _sanitize_error_message(str(exc))
            logger.warning("Chat embedding failed (project_id=%s): %s", project_id, msg)
            if any(k in msg.lower() for k in ("http ", "timed out", "not configured", "quota", "authentication", "unavailable")):
                raise ChatProviderUnavailableError(msg) from exc
            raise ChatGenerationError(msg) from exc
        except InvalidRetrievalQueryError as exc:
            raise ChatGenerationError(_sanitize_error_message(str(exc))) from exc

        if not retrieved_chunks:
            answer_text = (
                "No indexed records matched this project query scope, so there is not enough "
                "grounded information to answer reliably."
            )
            supporting_records = []
            missing_info = ["No matching project records retrieved for this query scope."]
            provider_name = "system"
            model_name = "grounded-fallback"
            prompt_version = CHAT_PROMPT_VERSION
        else:
            system_prompt, user_prompt = build_project_chat_prompts(
                project=project,
                question=message,
                retrieved_chunks=retrieved_chunks,
                recent_history=recent_history,
                activity=activity,
            )
            try:
                llm_response = await active_llm.generate_structured(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_schema=PROJECT_CHAT_RESPONSE_SCHEMA,
                )
            except Exception as exc:
                raise ChatProviderUnavailableError(
                    "AI provider is temporarily unavailable."
                ) from exc

            if (
                not llm_response.success
                or llm_response.provider_name == "disabled"
                or not isinstance(llm_response.data, dict)
            ):
                safe_msg = _sanitize_error_message(
                    llm_response.error_message
                    or "AI provider returned an invalid response."
                )
                logger.warning(
                    "Chat LLM failure (project_id=%s, conversation_id=%s, provider=%s, model=%s): %s",
                    project_id,
                    conversation_id,
                    llm_response.provider_name,
                    llm_response.model_name,
                    safe_msg,
                )
                lowered = safe_msg.lower()
                if llm_response.provider_name == "disabled" or any(
                    k in lowered
                    for k in (
                        "http ",
                        "timed out",
                        "not configured",
                        "quota",
                        "authentication",
                        "unavailable",
                        "request failed",
                    )
                ):
                    raise ChatProviderUnavailableError(safe_msg)
                raise ChatGenerationError(safe_msg)

            try:
                payload = LLMProjectChatPayload.model_validate(llm_response.data)
            except ValidationError as exc:
                raise ChatGenerationError(
                    "AI provider returned malformed structured chat output."
                ) from exc

            answer_text = payload.answer
            supporting_records = _filter_verified_citations(payload, retrieved_chunks)
            missing_info = payload.missing_information
            provider_name = llm_response.provider_name
            model_name = llm_response.model_name
            prompt_version = CHAT_PROMPT_VERSION

    if conversation.title == DEFAULT_CONVERSATION_TITLE:
        conversation.title = _derive_conversation_title(message)
    conversation.updated_at = func.now()

    user_msg = ProjectChatMessage(
        conversation_id=conversation.id,
        project_id=project_id,
        sender_role=ChatSenderRole.USER.value,
        author_user_id=user.id,
        content=message,
        supporting_records=[],
        missing_information=[],
    )
    assistant_msg = ProjectChatMessage(
        conversation_id=conversation.id,
        project_id=project_id,
        sender_role=ChatSenderRole.ASSISTANT.value,
        author_user_id=None,
        content=answer_text,
        supporting_records=supporting_records,
        missing_information=missing_info,
        provider_name=provider_name,
        model_name=model_name,
        prompt_version=prompt_version,
    )

    db.add_all([user_msg, assistant_msg])
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    await db.refresh(conversation)
    await db.refresh(user_msg)
    await db.refresh(assistant_msg)
    return conversation, user_msg, assistant_msg
