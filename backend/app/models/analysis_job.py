from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import relationship

from app.db.base import Base


class AnalysisJob(Base):
    """Tracks asynchronous AI analysis requests for uploaded evidence."""

    __tablename__ = "analysis_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_analysis_jobs_status_valid",
        ),
        # Prevent duplicate active (pending/processing) jobs for the same evidence
        Index(
            "uq_analysis_jobs_active_evidence",
            "evidence_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    evidence_id = Column(
        Integer,
        ForeignKey("evidences.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    activity_id = Column(
        Integer,
        ForeignKey("activities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requested_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    provider_name = Column(
        String(100),
        nullable=False,
        default="placeholder",
        server_default="placeholder",
    )
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    evidence = relationship("Evidence", back_populates="analysis_jobs")
    project = relationship("Project", back_populates="analysis_jobs")
    activity = relationship("Activity", back_populates="analysis_jobs")
    requested_by = relationship("User", back_populates="analysis_jobs")
    progress_records = relationship(
        "ProgressRecord",
        back_populates="analysis_job",
        passive_deletes=True,
    )
