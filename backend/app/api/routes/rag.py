from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.rag import RagSynchronizeResponse
from app.services import ai_factory
from app.services.ai_providers import BaseEmbeddingProvider
from app.services.project_service import ProjectNotFoundError, ProjectPermissionError
from app.services.rag_indexing_service import (
    EmbeddingProviderUnavailableError,
    RagEmbeddingError,
    _sanitize_log_text,
    index_project_documents,
)
from app.services.schedule_service import _verify_project_owner

router = APIRouter(prefix="/api/projects/{project_id}/rag", tags=["RAG"])


def get_rag_embedding_provider() -> BaseEmbeddingProvider:
    """Dependency providing the configured embedding provider (overridable in tests)."""
    return ai_factory.get_embedding_provider()


@router.post("/synchronize", response_model=RagSynchronizeResponse)
async def synchronize_project_rag_index(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    embedding_provider: BaseEmbeddingProvider = Depends(get_rag_embedding_provider),
) -> RagSynchronizeResponse:
    """Manually synchronize all RAG documents for an owned project (owning manager only)."""
    try:
        await _verify_project_owner(db, project_id, current_user)
        summary = await index_project_documents(
            db=db,
            project_id=project_id,
            embedding_provider=embedding_provider,
        )
    except ProjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ProjectPermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except EmbeddingProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_sanitize_log_text(str(exc)),
        ) from exc
    except RagEmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_sanitize_log_text(str(exc)),
        ) from exc

    return RagSynchronizeResponse.model_validate(summary)
