import hashlib
import logging
import math
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.models.rag_document import RagDocument
from app.services import ai_factory
from app.services.ai_providers import BaseEmbeddingProvider, DisabledEmbeddingProvider
from app.services.rag_document_service import (
    FormattedRagDocument,
    build_project_rag_documents,
)

logger = logging.getLogger(__name__)
_SECRET_PATTERN = re.compile(r"(AIza[0-9A-Za-z\-_]{10,}|https?://\S+|x-goog-api-key)", re.IGNORECASE)


class RagEmbeddingError(Exception):
    """Base error raised during RAG embedding generation or indexing."""


class EmbeddingProviderUnavailableError(RagEmbeddingError):
    """Raised when no active embedding provider is configured."""


class EmbeddingGenerationError(RagEmbeddingError):
    """Raised when the embedding provider fails or returns invalid output."""


class InvalidEmbeddingDimensionError(RagEmbeddingError):
    """Raised when an embedding vector does not match the configured vector dimension."""


@dataclass(frozen=True)
class IndexedDocumentResult:
    """Outcome of indexing a single formatted RAG document."""

    action: str  # "created", "updated", or "skipped"
    document: RagDocument


@dataclass(frozen=True)
class ProjectIndexingSummary:
    """Summary counts produced by incremental project RAG synchronization."""

    project_id: int
    total_documents: int
    created: int
    updated: int
    skipped: int
    deleted: int = 0


def _sanitize_log_text(message: str | None) -> str:
    """Prevent API keys, URLs, or control characters from leaking into logs."""
    if not message:
        return "Embedding synchronization failed."
    cleaned = " ".join(message.replace("\x00", "").split())
    if not cleaned or _SECRET_PATTERN.search(cleaned):
        return "Embedding synchronization failed due to a provider error."
    return cleaned[:300]


def compute_content_hash(content: str) -> str:
    """Compute a deterministic SHA-256 hex digest for document text."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


async def generate_validated_embedding(
    text: str,
    embedding_provider: BaseEmbeddingProvider | None = None,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
) -> list[float]:
    """Generate an embedding via the configured provider and validate its dimension."""
    cleaned_text = text.strip()
    if not cleaned_text:
        raise EmbeddingGenerationError("Cannot generate embedding for empty text.")

    provider = embedding_provider or ai_factory.get_embedding_provider()
    if isinstance(provider, DisabledEmbeddingProvider):
        raise EmbeddingProviderUnavailableError(provider.reason)

    try:
        response = await provider.generate_embedding(cleaned_text)
    except RagEmbeddingError:
        raise
    except Exception as exc:
        raise EmbeddingGenerationError("Embedding provider request failed unexpectedly.") from exc

    if not response.success:
        if response.provider_name == "disabled":
            raise EmbeddingProviderUnavailableError(
                response.error_message or "Embedding provider is disabled."
            )
        raise EmbeddingGenerationError(
            response.error_message or "Embedding generation failed."
        )

    vector = response.embedding
    if vector is None:
        raise EmbeddingGenerationError("Embedding provider returned no vector.")

    if len(vector) != expected_dimension:
        raise InvalidEmbeddingDimensionError(
            f"Expected {expected_dimension}-dimensional embedding, got {len(vector)}."
        )

    validated = [float(value) for value in vector]
    if not all(math.isfinite(value) for value in validated):
        raise EmbeddingGenerationError("Embedding vector contains non-finite values.")

    return validated


async def _upsert_rag_document(
    db: AsyncSession,
    document: FormattedRagDocument,
    existing: RagDocument | None,
    embedding_provider: BaseEmbeddingProvider,
    expected_dimension: int,
) -> IndexedDocumentResult:
    """Create, update, or skip a RagDocument based on its SHA-256 content hash."""
    if not document.content.strip():
        raise EmbeddingGenerationError("Document content cannot be empty.")

    content_hash = compute_content_hash(document.content)

    if existing is not None and existing.content_hash == content_hash:
        return IndexedDocumentResult(action="skipped", document=existing)

    embedding = await generate_validated_embedding(
        document.content,
        embedding_provider=embedding_provider,
        expected_dimension=expected_dimension,
    )

    if existing is not None:
        existing.activity_id = document.activity_id
        existing.content = document.content
        existing.content_hash = content_hash
        existing.embedding = embedding
        return IndexedDocumentResult(action="updated", document=existing)

    rag_doc = RagDocument(
        project_id=document.project_id,
        activity_id=document.activity_id,
        source_type=document.source_type,
        source_id=document.source_id,
        content=document.content,
        content_hash=content_hash,
        embedding=embedding,
    )
    db.add(rag_doc)
    return IndexedDocumentResult(action="created", document=rag_doc)


async def index_document(
    db: AsyncSession,
    document: FormattedRagDocument,
    embedding_provider: BaseEmbeddingProvider | None = None,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
) -> IndexedDocumentResult:
    """Incrementally index a single formatted RAG document inside a transaction."""
    provider = embedding_provider or ai_factory.get_embedding_provider()

    existing_result = await db.execute(
        select(RagDocument).where(
            RagDocument.project_id == document.project_id,
            RagDocument.source_type == document.source_type,
            RagDocument.source_id == document.source_id,
        )
    )
    existing = existing_result.scalar_one_or_none()

    try:
        result = await _upsert_rag_document(
            db=db,
            document=document,
            existing=existing,
            embedding_provider=provider,
            expected_dimension=expected_dimension,
        )
        if result.action != "skipped":
            await db.commit()
            await db.refresh(result.document)
        return result
    except Exception:
        await db.rollback()
        raise


async def index_project_documents(
    db: AsyncSession,
    project_id: int,
    embedding_provider: BaseEmbeddingProvider | None = None,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
) -> ProjectIndexingSummary:
    """Synchronize all RAG documents for one project (create, update, skip, prune).

    All required embeddings are generated and validated before mutating or pruning
    rag_documents so provider failures leave the existing index completely intact.
    """
    provider = embedding_provider or ai_factory.get_embedding_provider()
    if isinstance(provider, DisabledEmbeddingProvider):
        raise EmbeddingProviderUnavailableError(provider.reason)

    documents = await build_project_rag_documents(db, project_id)

    existing_rows = (
        await db.execute(
            select(RagDocument).where(RagDocument.project_id == project_id)
        )
    ).scalars().all()
    existing_by_source = {
        (row.source_type, row.source_id): row for row in existing_rows
    }

    current_keys = {(doc.source_type, doc.source_id) for doc in documents}
    obsolete_rows = [
        row
        for row in existing_rows
        if (row.source_type, row.source_id) not in current_keys
    ]

    pending_creates: list[tuple[FormattedRagDocument, str, list[float]]] = []
    pending_updates: list[tuple[RagDocument, FormattedRagDocument, str, list[float]]] = []
    seen_keys: set[tuple[str, int]] = set()
    skipped = 0

    for doc in documents:
        key = (doc.source_type, doc.source_id)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        if not doc.content.strip():
            raise EmbeddingGenerationError("Document content cannot be empty.")

        content_hash = compute_content_hash(doc.content)
        existing = existing_by_source.get(key)

        if existing is not None and existing.content_hash == content_hash:
            skipped += 1
            continue

        embedding = await generate_validated_embedding(
            doc.content,
            embedding_provider=provider,
            expected_dimension=expected_dimension,
        )
        if existing is not None:
            pending_updates.append((existing, doc, content_hash, embedding))
        else:
            pending_creates.append((doc, content_hash, embedding))

    created = len(pending_creates)
    updated = len(pending_updates)
    deleted = len(obsolete_rows)

    try:
        for doc, content_hash, embedding in pending_creates:
            db.add(
                RagDocument(
                    project_id=doc.project_id,
                    activity_id=doc.activity_id,
                    source_type=doc.source_type,
                    source_id=doc.source_id,
                    content=doc.content,
                    content_hash=content_hash,
                    embedding=embedding,
                )
            )

        for existing, doc, content_hash, embedding in pending_updates:
            existing.activity_id = doc.activity_id
            existing.content = doc.content
            existing.content_hash = content_hash
            existing.embedding = embedding

        for stale_row in obsolete_rows:
            await db.delete(stale_row)

        if created > 0 or updated > 0 or deleted > 0:
            await db.commit()
    except Exception:
        await db.rollback()
        raise

    return ProjectIndexingSummary(
        project_id=project_id,
        total_documents=len(documents),
        created=created,
        updated=updated,
        skipped=skipped,
        deleted=deleted,
    )


async def sync_project_rag_safely(
    project_id: int,
    embedding_provider: BaseEmbeddingProvider | None = None,
) -> ProjectIndexingSummary | None:
    """Run project RAG synchronization in an isolated session after a committed mutation.

    Failures never raise or roll back already-committed business transactions.
    """
    try:
        async with AsyncSessionLocal() as sync_db:
            return await index_project_documents(
                db=sync_db,
                project_id=project_id,
                embedding_provider=embedding_provider,
            )
    except Exception as exc:
        logger.warning(
            "Optional RAG synchronization did not complete for project_id=%s: %s",
            project_id,
            _sanitize_log_text(str(exc)),
        )
        return None
