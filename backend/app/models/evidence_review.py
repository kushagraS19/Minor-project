from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class EvidenceReviewEvent(Base):
    """Immutable audit trail for manager evidence review decisions and reassignments."""

    __tablename__ = "evidence_review_events"
    __table_args__ = (
        CheckConstraint(
            "action_type IN ('review', 'reassign_activity')",
            name="ck_evidence_review_events_action_valid",
        ),
        CheckConstraint(
            "previous_review_status IS NULL OR previous_review_status IN ('pending', 'approved', 'flagged', 'reupload_requested')",
            name="ck_evidence_review_events_prev_status_valid",
        ),
        CheckConstraint(
            "new_review_status IS NULL OR new_review_status IN ('pending', 'approved', 'flagged', 'reupload_requested')",
            name="ck_evidence_review_events_new_status_valid",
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
    action_type = Column(String(30), nullable=False)
    previous_review_status = Column(String(30), nullable=True)
    new_review_status = Column(String(30), nullable=True)
    previous_activity_id = Column(
        Integer,
        ForeignKey("activities.id", ondelete="SET NULL"),
        nullable=True,
    )
    new_activity_id = Column(
        Integer,
        ForeignKey("activities.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes = Column(Text, nullable=True)
    ai_advisory = Column(JSONB, nullable=True)
    acted_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    evidence = relationship("Evidence", back_populates="review_events")
    project = relationship("Project", back_populates="evidence_review_events")
    acted_by = relationship("User")
