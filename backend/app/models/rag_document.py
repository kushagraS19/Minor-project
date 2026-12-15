from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from app.core.config import settings
from app.db.base import Base


class RagDocument(Base):
    """Stores project-scoped text chunks and pgvector embeddings for RAG retrieval."""

    __tablename__ = "rag_documents"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source_type",
            "source_id",
            name="uq_rag_documents_project_source",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_rag_documents_content_not_empty",
        ),
        # Enforces that if activity_id is set, that activity belongs to project_id
        ForeignKeyConstraint(
            ["activity_id", "project_id"],
            ["activities.id", "activities.project_id"],
            ondelete="CASCADE",
            name="fk_rag_documents_activity_project",
        ),
        Index("ix_rag_documents_project_activity", "project_id", "activity_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    activity_id = Column(
        Integer,
        nullable=True,
        index=True,
    )
    source_type = Column(String(50), nullable=False, index=True)
    source_id = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    embedding = Column(Vector(settings.EMBEDDING_DIMENSION), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    project = relationship(
        "Project",
        back_populates="rag_documents",
        overlaps="activity,rag_documents",
    )
    activity = relationship(
        "Activity",
        back_populates="rag_documents",
        overlaps="project,rag_documents",
    )
