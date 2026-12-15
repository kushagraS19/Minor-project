from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import relationship

from app.db.base import Base


class Evidence(Base):
    """Stores photo/video construction evidence uploaded by assigned site engineers."""

    __tablename__ = "evidences"
    __table_args__ = (
        CheckConstraint(
            "media_type IN ('photo', 'video')",
            name="ck_evidences_media_type_valid",
        ),
        CheckConstraint(
            "file_size > 0",
            name="ck_evidences_file_size_positive",
        ),
        CheckConstraint(
            "distance_meters IS NULL OR distance_meters >= 0",
            name="ck_evidences_distance_non_negative",
        ),
        CheckConstraint(
            "gps_accuracy_meters IS NULL OR gps_accuracy_meters >= 0",
            name="ck_evidences_gps_accuracy_non_negative",
        ),
        CheckConstraint(
            "location_verification_status IN ('pending', 'verified', 'rejected', 'outside_geofence', 'unverified')",
            name="ck_evidences_location_status_valid",
        ),
        # Ensures the activity referenced by activity_id belongs to project_id
        ForeignKeyConstraint(
            ["activity_id", "project_id"],
            ["activities.id", "activities.project_id"],
            ondelete="CASCADE",
            name="fk_evidences_activity_project",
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
    uploaded_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_path = Column(String(500), nullable=False)
    original_filename = Column(String(255), nullable=False)
    media_type = Column(String(20), nullable=False)
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    captured_at = Column(DateTime(timezone=True), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    gps_accuracy_meters = Column(Float, nullable=True)
    distance_meters = Column(Float, nullable=True)
    location_verification_status = Column(
        String(50),
        nullable=False,
        default="unverified",
        server_default="unverified",
    )
    verified_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    project = relationship(
        "Project",
        back_populates="evidences",
        overlaps="activity,evidences",
    )
    activity = relationship(
        "Activity",
        back_populates="evidences",
        overlaps="evidences,project",
    )
    uploaded_by = relationship("User", back_populates="evidences")
    analysis_jobs = relationship(
        "AnalysisJob",
        back_populates="evidence",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    progress_records = relationship(
        "ProgressRecord",
        back_populates="evidence",
        passive_deletes=True,
    )
