from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal, get_session
from app.dependencies import require_roles
from app.models import User, UserRole
from app.schemas.admin import Analytics, Dashboard, DayRevenue, ExportTable
from app.services import analytics, exports, pricing
from app.utils.time import ist_today

router = APIRouter(prefix="/api/v1/admin", tags=["admin: analytics"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
MAX_RANGE_DAYS = 366


def _range(date_from: date | None, date_to: date | None, default_days: int = 30) -> tuple[date, date]:
    today = ist_today(pricing.utc_now())
    date_to = date_to or today
    date_from = date_from or date_to - timedelta(days=default_days - 1)
    if date_from > date_to:
        raise HTTPException(422, "The start date is after the end date.")
    if (date_to - date_from).days >= MAX_RANGE_DAYS:
        raise HTTPException(422, f"Choose at most {MAX_RANGE_DAYS} days.")
    return date_from, date_to


@router.get("/dashboard/stats", response_model=Dashboard)
async def dashboard(session: Session, _: Admin):
    return await analytics.dashboard(session)


@router.get("/analytics", response_model=Analytics)
async def all_analytics(session: Session, _: Admin, date_from: date | None = None, date_to: date | None = None):
    """Every report for one IST date range (both days included)."""
    start, end = _range(date_from, date_to)
    by_day = await analytics.revenue_by_day(session, start, end)
    return Analytics(
        date_from=start,
        date_to=end,
        totals=DayRevenue(date=end, orders=sum(d["orders"] for d in by_day), revenue=sum((d["revenue"] for d in by_day), analytics.ZERO)),
        sales_by_day=by_day,
        sales_by_category=await analytics.sales_by_category(session, start, end),
        sales_by_payment_method=await analytics.sales_by_payment_method(session, start, end),
        top_products=await analytics.top_products(session, start, end, limit=10),
        customer_cohorts=await analytics.customer_cohorts(session),
        cart_outcomes=await analytics.cart_outcomes(session, start, end),
        coupons=await analytics.coupon_report(session, start, end),
        search=await analytics.search_report(session, start, end),
    )


REPORTS = {
    "sales_by_day": analytics.revenue_by_day,
    "sales_by_category": analytics.sales_by_category,
    "sales_by_payment_method": analytics.sales_by_payment_method,
    "top_products": analytics.top_products,
    "cart_outcomes": analytics.cart_outcomes,
    "coupons": analytics.coupon_report,
    "search": analytics.search_report,
}


@router.get("/analytics/{report_type}")
async def one_report(
    report_type: Literal[
        "sales_by_day", "sales_by_category", "sales_by_payment_method", "top_products",
        "cart_outcomes", "coupons", "search", "customer_cohorts",
    ],
    session: Session,
    _: Admin,
    date_from: date | None = None,
    date_to: date | None = None,
):
    """One report on its own (the spec's /admin/analytics/{report_type})."""
    if report_type == "customer_cohorts":
        return await analytics.customer_cohorts(session)
    start, end = _range(date_from, date_to)
    return await REPORTS[report_type](session, start, end)


@router.get("/export", response_model=list[ExportTable])
async def export_tables(_: Admin):
    """Which tables can be exported, with their columns."""
    return [
        ExportTable(
            name=name,
            columns=[c.name for c in exports.columns(table)],
            date_fields=[f for f in ("created_at", "updated_at") if f in table.columns],
        )
        for name, table in exports.exportable().items()
    ]


@router.get("/export/{table_name}")
async def export_table(
    table_name: str,
    _: Admin,
    date_from: date | None = None,
    date_to: date | None = None,
    date_field: Annotated[Literal["created_at", "updated_at"], Query()] = "created_at",
):
    """Stream one table as CSV. With dates, only rows whose date_field falls in that IST range."""
    table = exports.exportable().get(table_name)
    if table is None:
        raise HTTPException(404, "No such table")
    if (date_from or date_to) and date_field not in table.columns:
        raise HTTPException(422, f"{table_name} has no {date_field} column to filter on.")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "The start date is after the end date.")

    async def body():
        # Its own session: the request's session is closed before a streamed body is sent
        async with SessionLocal() as session:
            async for chunk in exports.stream_csv(session, table, date_from, date_to, date_field):
                yield chunk

    span = f"_{date_from or 'start'}_{date_to or 'now'}" if (date_from or date_to) else ""
    return StreamingResponse(
        body(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{table_name}{span}.csv"'},
    )
