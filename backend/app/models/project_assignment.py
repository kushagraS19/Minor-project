from sqlalchemy import Column, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import relationship

from app.db.base import Base


class ProjectAssignment(Base):
    """Association model linking site engineers to assigned construction projects."""

    __tablename__ = "project_assignments"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "engineer_id",
            name="uq_project_assignments_project_engineer",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    engineer_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    project = relationship("Project", back_populates="engineer_assignments")
    engineer = relationship("User", back_populates="project_assignments")
