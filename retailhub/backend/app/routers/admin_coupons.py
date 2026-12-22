from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_roles
from app.models import Category, Coupon, Product, User, UserRole
from app.schemas.admin import CouponFields, CouponIn, CouponOut
from app.services import analytics, pricing

router = APIRouter(prefix="/api/v1/admin/coupons", tags=["admin: coupons"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]


def _status(c: Coupon) -> str:
    now = pricing.utc_now()
    if not c.is_active:
        return "inactive"
    if c.valid_until and c.valid_until <= now:
        return "expired"
    if c.valid_from and c.valid_from > now:
        return "scheduled"
    if c.usage_limit is not None and c.used_count >= c.usage_limit:
        return "used_up"
    return "active"


def _out(c: Coupon, perf: dict) -> CouponOut:
    stats = perf.get(c.id, {"orders": 0, "discount_given": 0, "revenue": 0})
    return CouponOut(
        id=c.id, code=c.code, description=c.description, discount_type=c.discount_type,
        discount_value=c.discount_value, min_order_amount=c.min_order_amount,
        max_discount_amount=c.max_discount_amount, usage_limit=c.usage_limit, per_user_limit=c.per_user_limit,
        valid_from=c.valid_from, valid_until=c.valid_until, is_active=c.is_active,
        applicable_categories=c.applicable_categories, applicable_products=c.applicable_products,
        used_count=c.used_count, status=_status(c), created_at=c.created_at, **stats,
    )


async def _check_targets(session: AsyncSession, body: CouponFields) -> None:
    if body.applicable_categories:
        found = set(await session.scalars(select(Category.id).where(Category.id.in_(body.applicable_categories))))
        if missing := set(body.applicable_categories) - found:
            raise HTTPException(422, f"Unknown category ids: {sorted(missing)}")
    if body.applicable_products:
        found = set(await session.scalars(select(Product.id).where(Product.id.in_(body.applicable_products))))
        if missing := set(body.applicable_products) - found:
            raise HTTPException(422, f"Unknown product ids: {sorted(missing)}")


@router.get("", response_model=list[CouponOut])
async def list_coupons(session: Session, _: Admin):
    perf = await analytics.coupon_performance(session)
    coupons = await session.scalars(select(Coupon).order_by(Coupon.created_at.desc(), Coupon.id.desc()))
    return [_out(c, perf) for c in coupons]


@router.post("", response_model=CouponOut, status_code=201)
async def create_coupon(body: CouponIn, session: Session, _: Admin):
    code = body.code.upper()
    if await session.scalar(select(Coupon.id).where(Coupon.code == code)):
        raise HTTPException(409, f"The code {code} already exists.")
    await _check_targets(session, body)
    coupon = Coupon(code=code, **body.model_dump(exclude={"code"}))
    session.add(coupon)
    await session.commit()
    await session.refresh(coupon)
    return _out(coupon, {})


@router.put("/{coupon_id}", response_model=CouponOut)
async def update_coupon(coupon_id: int, body: CouponFields, session: Session, _: Admin):
    """The code itself never changes: past orders and reports refer to it.
    Coupons are switched off with is_active, never deleted."""
    coupon = await session.get(Coupon, coupon_id)
    if coupon is None:
        raise HTTPException(404, "Coupon not found")
    if body.usage_limit is not None and body.usage_limit < coupon.used_count:
        raise HTTPException(422, f"It has already been used {coupon.used_count} times.")
    await _check_targets(session, body)
    for field, value in body.model_dump().items():
        setattr(coupon, field, value)
    await session.commit()
    await session.refresh(coupon)
    return _out(coupon, await analytics.coupon_performance(session))
