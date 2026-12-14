from sqlalchemy import CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Integer, Text, func
from sqlalchemy.orm import relationship

from app.db.base import Base


class ProgressUpdate(Base):
    """Stores historical progress updates recorded for an activity."""

    __tablename__ = "progress_updates"
    __table_args__ = (
        CheckConstraint(
            "progress_value >= 0 AND progress_value <= 100",
            name="ck_progress_updates_progress_value_range",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(
        Integer,
        ForeignKey("activities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    progress_value = Column(Float, nullable=False)
    notes = Column(Text, nullable=True)
    update_date = Column(Date, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Each progress update belongs to one activity
    activity = relationship("Activity", back_populates="progress_updates")
