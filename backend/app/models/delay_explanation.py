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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class DelayExplanation(Base):
    """Stores LLM-generated grounded explanations linked to a deterministic DelayAssessment."""

    __tablename__ = "delay_explanations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'failed')",
            name="ck_delay_explanations_status_valid",
        ),
        # Enforces that delay_assessment_id belongs to project_id
        ForeignKeyConstraint(
            ["delay_assessment_id", "project_id"],
            ["delay_assessments.id", "delay_assessments.project_id"],
            ondelete="CASCADE",
            name="fk_delay_explanations_assessment_project",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    delay_assessment_id = Column(
        Integer,
        nullable=False,
        index=True,
    )
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    summary_explanation = Column(Text, nullable=True)
    contributing_factors = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    missing_information = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    suggested_actions = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    retrieved_sources = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    provider_name = Column(String(100), nullable=False)
    model_name = Column(String(100), nullable=False)
    prompt_version = Column(
        String(50),
        nullable=False,
        default="v1",
        server_default="v1",
    )
    status = Column(String(20), nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    generated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    delay_assessment = relationship(
        "DelayAssessment",
        back_populates="delay_explanations",
        overlaps="delay_explanations,project",
    )
    project = relationship(
        "Project",
        back_populates="delay_explanations",
        overlaps="delay_assessment,delay_explanations",
    )
