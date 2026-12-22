"""Clickstream events sent by the browser.

POST /events/pageview                 one per route change (returns the view's id)
POST /events/pageview/{id}/duration   when the visitor leaves that page (sent with
                                      navigator.sendBeacon, so no auth header: the
                                      session id in the body must match instead)
POST /events/search-click             a search result was opened
GET  /recently-viewed                 products this shopper looked at last
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_optional_user
from app.models import PageType, User
from app.schemas.catalog import ProductSummary
from app.services import catalog, tracking

router = APIRouter(prefix="/api/v1", tags=["events"])
Session = Annotated[AsyncSession, Depends(get_session)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
SessionId = Field(pattern=tracking.SESSION_ID.pattern)


class PageViewIn(BaseModel):
    session_id: str = SessionId
    page_type: PageType
    page_identifier: str | None = Field(default=None, max_length=280)
    referrer_url: str | None = Field(default=None, max_length=500)
    utm_source: str | None = Field(default=None, max_length=100)
    utm_medium: str | None = Field(default=None, max_length=100)
    utm_campaign: str | None = Field(default=None, max_length=100)


class PageViewOut(BaseModel):
    id: int


class DurationIn(BaseModel):
    session_id: str = SessionId
    duration_seconds: int = Field(ge=0, le=86_400)


class SearchClickIn(BaseModel):
    session_id: str = SessionId
    search_id: int
    product_id: int


@router.post("/events/pageview", response_model=PageViewOut, status_code=201)
async def page_view(body: PageViewIn, request: Request, session: Session, user: OptionalUser):
    view = await tracking.record_page_view(
        session, user_id=user.id if user else None, user_agent=request.headers.get("user-agent"), **body.model_dump()
    )
    await session.commit()
    return PageViewOut(id=view.id)


@router.post("/events/pageview/{view_id}/duration", status_code=204)
async def page_view_duration(view_id: int, body: DurationIn, session: Session) -> Response:
    await tracking.set_duration(session, view_id, body.session_id, body.duration_seconds)
    await session.commit()
    return Response(status_code=204)  # same answer either way: nothing to learn by probing ids


@router.post("/events/search-click", status_code=204)
async def search_click(body: SearchClickIn, session: Session) -> Response:
    await tracking.record_click(session, body.search_id, body.session_id, body.product_id)
    await session.commit()
    return Response(status_code=204)


@router.get("/recently-viewed", response_model=list[ProductSummary])
async def recently_viewed(
    session: Session,
    user: OptionalUser,
    x_session_id: Annotated[str | None, Header()] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
):
    session_id = x_session_id if x_session_id and tracking.SESSION_ID.fullmatch(x_session_id) else None
    ids = await tracking.recently_viewed_ids(session, user_id=user.id if user else None, session_id=session_id, limit=limit)
    return await catalog.summaries_by_ids(session, ids)
