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
    func,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class Project(Base):
    """Represents a construction project managed in SiteSightAI."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "site_latitude IS NULL OR (site_latitude >= -90 AND site_latitude <= 90)",
            name="ck_projects_site_latitude_range",
        ),
        CheckConstraint(
            "site_longitude IS NULL OR (site_longitude >= -180 AND site_longitude <= 180)",
            name="ck_projects_site_longitude_range",
        ),
        CheckConstraint(
            "(site_latitude IS NULL AND site_longitude IS NULL) "
            "OR (site_latitude IS NOT NULL AND site_longitude IS NOT NULL)",
            name="ck_projects_site_coordinates_pair",
        ),
        CheckConstraint(
            "geofence_radius_meters > 0",
            name="ck_projects_geofence_radius_positive",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    location = Column(String(255), nullable=True)
    site_latitude = Column(Float, nullable=True)
    site_longitude = Column(Float, nullable=True)
    geofence_radius_meters = Column(
        Float,
        nullable=False,
        default=100.0,
        server_default="100.0",
    )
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
    analysis_jobs = relationship(
        "AnalysisJob",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    progress_records = relationship(
        "ProgressRecord",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="activity,progress_records",
    )
    rag_documents = relationship(
        "RagDocument",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="activity,rag_documents",
    )
    delay_explanations = relationship(
        "DelayExplanation",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="delay_assessment,delay_explanations",
    )
    chat_conversations = relationship(
        "ProjectChatConversation",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    evidence_review_events = relationship(
        "EvidenceReviewEvent",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    schedule_uploads = relationship(
        "ScheduleUpload",
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
