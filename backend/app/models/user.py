from enum import Enum

from sqlalchemy import CheckConstraint, Column, DateTime, Integer, String, func
from sqlalchemy.orm import relationship

from app.db.base import Base


class UserRole(str, Enum):
    """Allowed user roles in SiteSightAI."""

    PROJECT_MANAGER = "project_manager"
    SITE_ENGINEER = "site_engineer"
    SUPER_ADMIN = "super_admin"


class User(Base):
    """Represents a user who can create and own construction projects."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('project_manager', 'site_engineer', 'super_admin')",
            name="ck_users_role_valid",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(
        String(50),
        nullable=False,
        default=UserRole.PROJECT_MANAGER.value,
        server_default=UserRole.PROJECT_MANAGER.value,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # One user can own multiple projects
    projects = relationship(
        "Project",
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # Site engineer assignments across projects
    project_assignments = relationship(
        "ProjectAssignment",
        back_populates="engineer",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    assigned_projects = relationship(
        "Project",
        secondary="project_assignments",
        back_populates="assigned_engineers",
        viewonly=True,
    )
    evidences = relationship(
        "Evidence",
        foreign_keys="Evidence.uploaded_by_id",
        back_populates="uploaded_by",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    analysis_jobs = relationship(
        "AnalysisJob",
        back_populates="requested_by",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    progress_records = relationship(
        "ProgressRecord",
        foreign_keys="ProgressRecord.recorded_by_id",
        back_populates="recorded_by",
        passive_deletes=True,
    )
