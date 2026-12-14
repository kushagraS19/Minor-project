from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from app.db.base import Base


class Project(Base):
    """Represents a construction project managed in SiteSightAI."""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    location = Column(String(255), nullable=True)
    planned_start_date = Column(Date, nullable=False)
    planned_end_date = Column(Date, nullable=False)
    status = Column(String(50), nullable=False, default="planned")
    created_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    owner = relationship("User", back_populates="projects")
    activities = relationship(
        "Activity",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    milestones = relationship(
        "Milestone",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    analysis_results = relationship(
        "AnalysisResult",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    delay_assessments = relationship(
        "DelayAssessment",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    engineer_assignments = relationship(
        "ProjectAssignment",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    assigned_engineers = relationship(
        "User",
        secondary="project_assignments",
        back_populates="assigned_projects",
        viewonly=True,
    )
    evidences = relationship(
        "Evidence",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="activity,evidences",
    )
