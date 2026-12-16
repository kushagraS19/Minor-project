from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class ProgressRecord(Base):
    """Stores AI-estimated or manager-confirmed activity progress history."""

    __tablename__ = "progress_records"
    __table_args__ = (
        CheckConstraint(
            "source IN ('ai_estimate', 'manual_confirmation')",
            name="ck_progress_records_source_valid",
        ),
        CheckConstraint(
            "approval_status IN ('pending_approval', 'approved', 'corrected', 'rejected')",
            name="ck_progress_records_approval_status_valid",
        ),
        CheckConstraint(
            "progress_percentage >= 0 AND progress_percentage <= 100",
            name="ck_progress_records_percentage_range",
        ),
        CheckConstraint(
            "approved_progress_percentage IS NULL OR (approved_progress_percentage >= 0 AND approved_progress_percentage <= 100)",
            name="ck_progress_records_approved_pct_range",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_progress_records_confidence_range",
        ),
        # Ensures the activity belongs to the specified project
        ForeignKeyConstraint(
            ["activity_id", "project_id"],
            ["activities.id", "activities.project_id"],
            ondelete="CASCADE",
            name="fk_progress_records_activity_project",
        ),
        # At most one AI-estimated ProgressRecord per AnalysisJob (manual records and NULL jobs unaffected)
        Index(
            "uq_progress_records_ai_estimate_job",
            "analysis_job_id",
            unique=True,
            postgresql_where=text("source = 'ai_estimate' AND analysis_job_id IS NOT NULL"),
        ),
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
        nullable=False,
        index=True,
    )
    evidence_id = Column(
        Integer,
        ForeignKey("evidences.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    analysis_job_id = Column(
        Integer,
        ForeignKey("analysis_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    schedule_version_id = Column(
        Integer,
        ForeignKey("schedule_uploads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recorded_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source = Column(String(30), nullable=False, index=True)
    approval_status = Column(
        String(30),
        nullable=False,
        default="pending_approval",
        server_default="pending_approval",
        index=True,
    )
    reviewed_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    approved_progress_percentage = Column(Float, nullable=True)
    progress_percentage = Column(Float, nullable=False)
    remaining_work_estimate = Column(Text, nullable=True)
    confidence_score = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    project = relationship(
        "Project",
        back_populates="progress_records",
        overlaps="activity,progress_records",
    )
    activity = relationship(
        "Activity",
        back_populates="progress_records",
        overlaps="progress_records,project",
    )
    evidence = relationship("Evidence", back_populates="progress_records")
    analysis_job = relationship("AnalysisJob", back_populates="progress_records")
    recorded_by = relationship(
        "User",
        foreign_keys=[recorded_by_id],
        back_populates="progress_records",
    )
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])
    schedule_version = relationship("ScheduleUpload")
