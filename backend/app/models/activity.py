from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class Activity(Base):
    """Represents a construction activity within a project."""

    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="ck_activities_progress_range",
        ),
        # Needed so DelayAssessment can reference (id, project_id) via a composite FK
        UniqueConstraint("id", "project_id", name="uq_activities_id_project_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    planned_start_date = Column(Date, nullable=False)
    planned_end_date = Column(Date, nullable=False)
    progress = Column(Float, nullable=False, default=0.0)
    status = Column(String(50), nullable=False, default="not_started")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    project = relationship("Project", back_populates="activities")
    progress_updates = relationship(
        "ProgressUpdate",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    analysis_results = relationship(
        "AnalysisResult",
        back_populates="activity",
        passive_deletes=True,
    )
    delay_assessments = relationship(
        "DelayAssessment",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="delay_assessments,project",
    )
    evidences = relationship(
        "Evidence",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="evidences,project",
    )
    analysis_jobs = relationship(
        "AnalysisJob",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    progress_records = relationship(
        "ProgressRecord",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="progress_records,project",
    )
    rag_documents = relationship(
        "RagDocument",
        back_populates="activity",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="project,rag_documents",
    )
