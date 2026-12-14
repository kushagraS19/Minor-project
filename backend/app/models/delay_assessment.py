from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class DelayAssessment(Base):
    """Stores delay assessment records for a project activity."""

    __tablename__ = "delay_assessments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('on_track', 'at_risk', 'delayed', 'not_yet_due')",
            name="ck_delay_assessments_status_valid",
        ),
        CheckConstraint(
            "variance_days >= 0",
            name="ck_delay_assessments_variance_days_non_negative",
        ),
        # Ensures the referenced activity belongs to the referenced project
        ForeignKeyConstraint(
            ["activity_id", "project_id"],
            ["activities.id", "activities.project_id"],
            ondelete="CASCADE",
            name="fk_delay_assessments_activity_project",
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
    variance_days = Column(Integer, nullable=False, default=0)
    status = Column(String(50), nullable=False)
    explanation = Column(Text, nullable=True)
    assessed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    project = relationship(
        "Project",
        back_populates="delay_assessments",
        overlaps="activity,delay_assessments",
    )
    activity = relationship(
        "Activity",
        back_populates="delay_assessments",
        overlaps="delay_assessments,project",
    )
