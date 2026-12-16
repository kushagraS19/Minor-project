from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class ScheduleUpload(Base):
    """Stores uploaded project schedule documents, AI extraction drafts, and manager approvals."""

    __tablename__ = "schedule_uploads"
    __table_args__ = (
        CheckConstraint(
            "file_type IN ('pdf', 'xlsx', 'csv')",
            name="ck_schedule_uploads_file_type_valid",
        ),
        CheckConstraint(
            "file_size > 0",
            name="ck_schedule_uploads_file_size_positive",
        ),
        CheckConstraint(
            "status IN ('extracted', 'approved', 'rejected', 'failed')",
            name="ck_schedule_uploads_status_valid",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uploaded_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    approved_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    original_filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    file_path = Column(String(500), nullable=False)
    status = Column(
        String(30),
        nullable=False,
        default="extracted",
        server_default="extracted",
        index=True,
    )
    extracted_payload = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    approved_payload = Column(JSONB, nullable=True)
    provider_name = Column(String(100), nullable=True)
    model_name = Column(String(100), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    project = relationship("Project", back_populates="schedule_uploads")
    uploaded_by = relationship("User", foreign_keys=[uploaded_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])

