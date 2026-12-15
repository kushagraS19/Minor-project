from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.rag_document import RagDocument
from app.services.ai_providers import BaseEmbeddingProvider
from app.services.rag_indexing_service import generate_validated_embedding

DEFAULT_TOP_K = 5
MAX_TOP_K = 20


class InvalidRetrievalQueryError(ValueError):
    """Raised when retrieval query parameters are empty or out of bounds."""


@dataclass(frozen=True)
class RetrievedRagChunk:
    """Project-scoped document chunk returned from pgvector similarity search."""

    id: int
    project_id: int
    activity_id: int | None
    source_type: str
    source_id: int
    content: str
    distance: float
    similarity: float


async def retrieve_relevant_documents(
    db: AsyncSession,
    project_id: int,
    query: str,
    activity_id: int | None = None,
    top_k: int = DEFAULT_TOP_K,
    embedding_provider: BaseEmbeddingProvider | None = None,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
) -> list[RetrievedRagChunk]:
    """Retrieve top-k semantically similar documents strictly isolated to one project."""
    if project_id <= 0:
        raise InvalidRetrievalQueryError("project_id must be a positive integer.")
    if activity_id is not None and activity_id <= 0:
        raise InvalidRetrievalQueryError("activity_id must be a positive integer.")
    if not isinstance(query, str) or not query.strip():
        raise InvalidRetrievalQueryError("Search query cannot be empty.")
    if top_k < 1 or top_k > MAX_TOP_K:
        raise InvalidRetrievalQueryError(
            f"top_k must be between 1 and {MAX_TOP_K}."
        )

    query_embedding = await generate_validated_embedding(
        query,
        embedding_provider=embedding_provider,
        expected_dimension=expected_dimension,
    )

    distance_expr = RagDocument.embedding.cosine_distance(query_embedding).label("distance")

    # Always filter by project_id in SQL before computing distance rankings
    stmt = select(RagDocument, distance_expr).where(RagDocument.project_id == project_id)

    if activity_id is not None:
        stmt = stmt.where(
            or_(
                RagDocument.activity_id == activity_id,
                RagDocument.activity_id.is_(None),
            )
        )

    stmt = stmt.order_by(distance_expr.asc(), RagDocument.id.asc()).limit(top_k)

    rows = (await db.execute(stmt)).all()
    results: list[RetrievedRagChunk] = []
    for doc, raw_distance in rows:
        distance = float(raw_distance)
        results.append(
            RetrievedRagChunk(
                id=doc.id,
                project_id=doc.project_id,
                activity_id=doc.activity_id,
                source_type=doc.source_type,
                source_id=doc.source_id,
                content=doc.content,
                distance=distance,
                similarity=round(1.0 - distance, 6),
            )
        )

    return results
