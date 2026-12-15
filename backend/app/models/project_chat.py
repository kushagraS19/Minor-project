from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base


class ProjectChatConversation(Base):
    """Stores a project-scoped conversation thread for a project manager."""

    __tablename__ = "project_chat_conversations"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "project_id",
            name="uq_project_chat_conversations_id_project",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = Column(
        String(200),
        nullable=False,
        default="New Project Conversation",
        server_default="New Project Conversation",
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    project = relationship("Project", back_populates="chat_conversations")
    created_by = relationship("User")
    messages = relationship(
        "ProjectChatMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProjectChatMessage.id.asc()",
        overlaps="project",
    )


class ProjectChatMessage(Base):
    """Stores an individual grounded turn inside a project-scoped conversation."""

    __tablename__ = "project_chat_messages"
    __table_args__ = (
        CheckConstraint(
            "sender_role IN ('user', 'assistant')",
            name="ck_project_chat_messages_sender_role_valid",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "project_id"],
            ["project_chat_conversations.id", "project_chat_conversations.project_id"],
            ondelete="CASCADE",
            name="fk_project_chat_messages_conversation_project",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, nullable=False, index=True)
    project_id = Column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_role = Column(String(20), nullable=False)
    author_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    content = Column(Text, nullable=False)
    supporting_records = Column(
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
    provider_name = Column(String(100), nullable=True)
    model_name = Column(String(100), nullable=True)
    prompt_version = Column(String(50), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    conversation = relationship(
        "ProjectChatConversation",
        back_populates="messages",
        overlaps="project",
    )
    project = relationship(
        "Project",
        overlaps="conversation,messages",
    )
    author = relationship("User")
