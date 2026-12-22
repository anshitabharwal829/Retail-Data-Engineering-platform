from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_user
from app.models import Notification, User
from app.schemas.engagement import NotificationOut, NotificationPage, UnreadCount
from app.services import notifications, pricing

router = APIRouter(prefix="/api/v1/me/notifications", tags=["notifications"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(
        id=n.id, type=n.type, title=n.title, message=n.message, is_read=n.is_read,
        link=notifications.link(n), created_at=n.created_at,
    )


async def _unread(session: AsyncSession, user: User) -> int:
    return await session.scalar(
        select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    ) or 0


@router.get("", response_model=NotificationPage)
async def list_notifications(
    session: Session,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    before: Annotated[int | None, Query(ge=1, description="id of the last one already shown")] = None,
    unread_only: bool = False,
):
    filters = [Notification.user_id == user.id]
    if before:
        filters.append(Notification.id < before)  # ids grow with time: newest first
    if unread_only:
        filters.append(Notification.is_read.is_(False))
    rows = list(
        await session.scalars(select(Notification).where(*filters).order_by(Notification.id.desc()).limit(limit + 1))
    )
    more = len(rows) > limit
    rows = rows[:limit]
    return NotificationPage(
        items=[_out(n) for n in rows],
        unread_count=await _unread(session, user),
        next_cursor=rows[-1].id if more else None,
    )


@router.get("/unread-count", response_model=UnreadCount)
async def unread_count(session: Session, user: CurrentUser):
    """Cheap enough for the header bell to poll."""
    return UnreadCount(unread_count=await _unread(session, user))


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(notification_id: int, session: Session, user: CurrentUser):
    n = await session.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    if not n.is_read:
        n.is_read, n.read_at = True, pricing.utc_now()
        await session.commit()
        await session.refresh(n)
    return _out(n)


@router.post("/read-all", response_model=UnreadCount)
async def mark_all_read(session: Session, user: CurrentUser):
    await session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=pricing.utc_now())
    )
    await session.commit()
    return UnreadCount(unread_count=0)
