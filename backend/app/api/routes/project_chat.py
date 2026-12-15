from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.project_chat import (
    ProjectChatConversationCreateRequest,
    ProjectChatConversationDetailResponse,
    ProjectChatConversationResponse,
    ProjectChatMessageRequest,
    ProjectChatMessageResponse,
    ProjectChatTurnResponse,
)
from app.services import ai_factory
from app.services.ai_providers import BaseEmbeddingProvider, BaseLLMProvider
from app.services.project_chat_service import (
    ChatGenerationError,
    ChatProviderUnavailableError,
    ProjectChatConversationNotFoundError,
    create_chat_conversation,
    get_chat_conversation_with_messages,
    list_chat_conversations,
    send_project_chat_message,
)
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.schedule_service import ActivityNotFoundError

router = APIRouter(
    prefix="/api/projects/{project_id}/chat",
    tags=["Project Intelligence Chat"],
)


def get_chat_llm_provider() -> BaseLLMProvider:
    """Dependency providing the configured LLM provider (overridable in tests)."""
    return ai_factory.get_llm_provider()


def get_chat_embedding_provider() -> BaseEmbeddingProvider:
    """Dependency providing the configured embedding provider (overridable in tests)."""
    return ai_factory.get_embedding_provider()


def _handle_chat_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (
            ProjectNotFoundError,
            ActivityNotFoundError,
            ProjectChatConversationNotFoundError,
        ),
    ):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ProjectPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ChatProviderUnavailableError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        )
    if isinstance(exc, ChatGenerationError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/conversations",
    response_model=ProjectChatConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    project_id: int,
    payload: ProjectChatConversationCreateRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectChatConversationResponse:
    """Create a project-scoped conversation for the owning project manager."""
    title = payload.title if payload else None
    try:
        conversation = await create_chat_conversation(
            db=db,
            project_id=project_id,
            user=current_user,
            title=title,
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_chat_error(exc) from exc
    return ProjectChatConversationResponse.model_validate(conversation)


@router.get(
    "/conversations",
    response_model=list[ProjectChatConversationResponse],
)
async def list_conversations(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectChatConversationResponse]:
    """List project-scoped conversations for the owning project manager."""
    try:
        conversations = await list_chat_conversations(
            db=db,
            project_id=project_id,
            user=current_user,
        )
    except (ProjectNotFoundError, ProjectPermissionError) as exc:
        raise _handle_chat_error(exc) from exc
    return [ProjectChatConversationResponse.model_validate(c) for c in conversations]


@router.get(
    "/conversations/{conversation_id}",
    response_model=ProjectChatConversationDetailResponse,
)
async def get_conversation(
    project_id: int,
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectChatConversationDetailResponse:
    """Retrieve one project-scoped conversation and its chronological message history."""
    try:
        conversation, messages = await get_chat_conversation_with_messages(
            db=db,
            project_id=project_id,
            conversation_id=conversation_id,
            user=current_user,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ProjectChatConversationNotFoundError,
    ) as exc:
        raise _handle_chat_error(exc) from exc

    return ProjectChatConversationDetailResponse(
        id=conversation.id,
        project_id=conversation.project_id,
        created_by_id=conversation.created_by_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[ProjectChatMessageResponse.model_validate(m) for m in messages],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ProjectChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_conversation_message(
    project_id: int,
    conversation_id: int,
    payload: ProjectChatMessageRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm_provider: BaseLLMProvider = Depends(get_chat_llm_provider),
    embedding_provider: BaseEmbeddingProvider = Depends(get_chat_embedding_provider),
) -> ProjectChatTurnResponse:
    """Ask a question grounded in project RAG records inside a project conversation."""
    try:
        conversation, user_msg, assistant_msg = await send_project_chat_message(
            db=db,
            project_id=project_id,
            conversation_id=conversation_id,
            user=current_user,
            message=payload.message,
            activity_id=payload.activity_id,
            top_k=payload.top_k,
            llm_provider=llm_provider,
            embedding_provider=embedding_provider,
        )
    except (
        ProjectNotFoundError,
        ProjectPermissionError,
        ActivityNotFoundError,
        ProjectChatConversationNotFoundError,
        ChatProviderUnavailableError,
        ChatGenerationError,
    ) as exc:
        raise _handle_chat_error(exc) from exc

    return ProjectChatTurnResponse(
        conversation=ProjectChatConversationResponse.model_validate(conversation),
        user_message=ProjectChatMessageResponse.model_validate(user_msg),
        assistant_message=ProjectChatMessageResponse.model_validate(assistant_msg),
    )
