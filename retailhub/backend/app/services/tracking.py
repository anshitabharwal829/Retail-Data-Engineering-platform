"""Clickstream: page views, searches and the result a searcher clicked.

A "session" is the browser's visit: the frontend makes a random id, keeps it while
the visitor is active and starts a new one after 30 idle minutes (like web analytics
tools do). Guests and signed-in shoppers both have one; user_id is set only when
signed in, so a session can start anonymous and become known after sign-in.
"""

import re
import secrets
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeviceType, PageType, PageView, Product, SearchLog

SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_DURATION = 4 * 60 * 60  # a tab left open overnight is not a 10-hour read


def clean_session_id(value: str | None) -> str:
    """The browser's session id, or a one-off id for clients that send none (API scripts)."""
    if value and SESSION_ID.fullmatch(value):
        return value
    return f"api-{secrets.token_urlsafe(12)}"


def parse_user_agent(user_agent: str | None) -> tuple[DeviceType, str | None]:
    """Device type and browser family from the User-Agent header (rough, as in most analytics)."""
    ua = user_agent or ""
    if re.search(r"iPad|Tablet|Android(?!.*Mobile)", ua):
        device = DeviceType.TABLET
    elif re.search(r"Mobi|iPhone|Android", ua):
        device = DeviceType.MOBILE
    else:
        device = DeviceType.DESKTOP
    # Order matters: Edge and Opera also say "Chrome", and Chrome also says "Safari"
    for pattern, name in (
        (r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"SamsungBrowser", "Samsung Internet"),
        (r"Firefox/|FxiOS", "Firefox"), (r"Chrome/|CriOS", "Chrome"), (r"Safari/", "Safari"),
    ):
        if re.search(pattern, ua):
            return device, name
    return device, None


async def record_page_view(
    session: AsyncSession,
    *,
    user_id: int | None,
    session_id: str,
    page_type: PageType,
    page_identifier: str | None,
    referrer_url: str | None,
    utm_source: str | None,
    utm_medium: str | None,
    utm_campaign: str | None,
    user_agent: str | None,
) -> PageView:
    device, browser = parse_user_agent(user_agent)
    view = PageView(
        user_id=user_id, session_id=session_id, page_type=page_type, page_identifier=page_identifier,
        referrer_url=referrer_url, utm_source=utm_source, utm_medium=utm_medium, utm_campaign=utm_campaign,
        device_type=device, browser=browser,
    )
    session.add(view)
    await session.flush()
    return view


async def set_duration(session: AsyncSession, view_id: int, session_id: str, seconds: int) -> bool:
    """Only the same browser session can set it, and only once."""
    result = await session.execute(
        update(PageView)
        .where(PageView.id == view_id, PageView.session_id == session_id, PageView.duration_seconds.is_(None))
        .values(duration_seconds=min(max(seconds, 0), MAX_DURATION))
    )
    return cast(CursorResult[Any], result).rowcount == 1


async def log_search(
    session: AsyncSession, *, user_id: int | None, session_id: str, query: str, filters: dict, results_count: int
) -> SearchLog:
    entry = SearchLog(
        user_id=user_id, session_id=session_id, query_text=query[:200],
        filters_applied=filters or None, results_count=results_count,
    )
    session.add(entry)
    await session.flush()
    return entry


async def record_click(session: AsyncSession, search_id: int, session_id: str, product_id: int) -> bool:
    """The first result clicked from that search. Same session only."""
    if await session.get(Product, product_id) is None:
        return False
    result = await session.execute(
        update(SearchLog)
        .where(SearchLog.id == search_id, SearchLog.session_id == session_id, SearchLog.clicked_product_id.is_(None))
        .values(clicked_product_id=product_id)
    )
    return cast(CursorResult[Any], result).rowcount == 1


async def recently_viewed_ids(session: AsyncSession, *, user_id: int | None, session_id: str | None, limit: int) -> list[int]:
    """Products this shopper opened most recently (by account when signed in, else by session)."""
    if user_id is None and not session_id:
        return []
    owner = PageView.user_id == user_id if user_id is not None else PageView.session_id == session_id
    last_seen = func.max(PageView.id)
    rows = await session.execute(
        select(Product.id)
        .join(PageView, PageView.page_identifier == Product.slug)
        .where(owner, PageView.page_type == PageType.PRODUCT)
        .group_by(Product.id)
        .order_by(last_seen.desc())
        .limit(limit)
    )
    return list(rows.scalars())
