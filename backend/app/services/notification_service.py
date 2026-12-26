from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification
from app.models.project_assignment import ProjectAssignment


class NotificationNotFoundError(Exception):
    """Raised when a notification does not exist for the authenticated user."""


def create_notification(
    db: AsyncSession,
    *,
    recipient_id: int | None,
    actor_id: int | None,
    project_id: int | None,
    event_type: str,
    title: str,
    message: str,
    link_path: str | None = None,
) -> Notification | None:
    """Queue an in-app notification on the active transaction, skipping self-notifications."""
    if recipient_id is None or recipient_id == actor_id:
        return None
    notification = Notification(
        recipient_id=recipient_id,
        actor_id=actor_id,
        project_id=project_id,
        event_type=event_type[:60],
        title=title[:160],
        message=message[:1000],
        link_path=link_path[:255] if link_path else None,
        is_read=False,
    )
    db.add(notification)
    return notification


async def notify_project_engineers(
    db: AsyncSession,
    *,
    project_id: int,
    actor_id: int | None,
    event_type: str,
    title: str,
    message: str,
    link_path: str | None = None,
) -> list[Notification]:
    """Queue one notification per site engineer assigned to the given project."""
    engineer_ids = (
        await db.execute(
            select(ProjectAssignment.engineer_id).where(
                ProjectAssignment.project_id == project_id
            )
        )
    ).scalars().all()
    created: list[Notification] = []
    for engineer_id in dict.fromkeys(int(eid) for eid in engineer_ids if eid is not None):
        item = create_notification(
            db,
            recipient_id=engineer_id,
            actor_id=actor_id,
            project_id=project_id,
            event_type=event_type,
            title=title,
            message=message,
            link_path=link_path,
        )
        if item is not None:
            created.append(item)
    return created


async def get_unread_notification_count(db: AsyncSession, user_id: int) -> int:
    """Return unread notification count scoped strictly to recipient user_id."""
    result = await db.execute(
        select(func.count(Notification.id)).where(
            Notification.recipient_id == user_id,
            Notification.is_read.is_(False),
        )
    )
    return int(result.scalar_one())


async def list_user_notifications(
    db: AsyncSession,
    user_id: int,
    *,
    unread_only: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> tuple[list[Notification], int, int]:
    """Return newest-first notifications, unread count, and total matching count for user_id."""
    base_filter = [Notification.recipient_id == user_id]
    if unread_only:
        base_filter.append(Notification.is_read.is_(False))

    total = int(
        (await db.execute(select(func.count(Notification.id)).where(*base_filter))).scalar_one()
    )
    unread_count = await get_unread_notification_count(db, user_id)
    rows = (
        await db.execute(
            select(Notification)
            .where(*base_filter)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return list(rows), unread_count, total


async def mark_notification_read(
    db: AsyncSession,
    notification_id: int,
    user_id: int,
) -> Notification:
    """Mark one notification owned by user_id as read."""
    notification = (
        await db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.recipient_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if notification is None:
        raise NotificationNotFoundError("Notification not found.")

    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(notification)
    return notification


async def mark_all_notifications_read(db: AsyncSession, user_id: int) -> int:
    """Mark all unread notifications belonging to user_id as read."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Notification)
        .where(
            Notification.recipient_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    return int(result.rowcount or 0)
