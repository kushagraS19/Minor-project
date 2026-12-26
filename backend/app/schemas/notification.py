from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    """Single in-app notification returned to the authenticated recipient."""

    id: int
    recipient_id: int
    actor_id: int | None = None
    project_id: int | None = None
    event_type: str
    title: str
    message: str
    link_path: str | None = None
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    """Paginated notification list with recipient unread summary."""

    items: list[NotificationResponse]
    unread_count: int
    total: int


class NotificationUnreadCountResponse(BaseModel):
    """Unread notification counter for topbar badge polling."""

    unread_count: int


class NotificationMarkAllReadResponse(BaseModel):
    """Number of unread notifications transitioned to read."""

    updated_count: int
