from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_user
from app.models import Address, User, Wallet
from app.schemas.account import AddressIn, AddressOut, AddressUpdate, WalletOut

router = APIRouter(prefix="/api/v1/me", tags=["account"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def own_address(session: AsyncSession, user: User, address_id: int) -> Address:
    address = await session.get(Address, address_id)
    if address is None or address.user_id != user.id or not address.is_active:
        raise HTTPException(404, "Address not found")
    return address


async def _clear_default(session: AsyncSession, user: User) -> None:
    await session.execute(
        update(Address).where(Address.user_id == user.id, Address.is_default).values(is_default=False)
    )


async def _active(session: AsyncSession, user: User) -> list[Address]:
    rows = await session.scalars(
        select(Address)
        .where(Address.user_id == user.id, Address.is_active)
        .order_by(Address.is_default.desc(), Address.id.desc())
    )
    return list(rows)


@router.get("/addresses", response_model=list[AddressOut])
async def list_addresses(session: Session, user: CurrentUser):
    return await _active(session, user)


@router.post("/addresses", response_model=AddressOut, status_code=201)
async def add_address(body: AddressIn, session: Session, user: CurrentUser):
    first = not await _active(session, user)
    if body.is_default:
        await _clear_default(session, user)
    address = Address(user_id=user.id, **body.model_dump() | {"is_default": body.is_default or first})
    session.add(address)
    await session.commit()
    await session.refresh(address)
    return address


@router.patch("/addresses/{address_id}", response_model=AddressOut)
async def edit_address(address_id: int, body: AddressUpdate, session: Session, user: CurrentUser):
    """Saves a new row and retires the old one, so past orders keep the address they used."""
    old = await own_address(session, user, address_id)
    keep_default = old.is_default
    old.is_active, old.is_default = False, False
    if body.is_default:
        await _clear_default(session, user)
    new = Address(user_id=user.id, **body.model_dump() | {"is_default": body.is_default or keep_default})
    session.add(new)
    await session.commit()
    await session.refresh(new)
    return new


@router.delete("/addresses/{address_id}", status_code=204)
async def delete_address(address_id: int, session: Session, user: CurrentUser):
    address = await own_address(session, user, address_id)
    was_default = address.is_default
    address.is_active, address.is_default = False, False  # soft delete
    await session.flush()
    if was_default:
        remaining = await _active(session, user)
        if remaining:
            remaining[0].is_default = True
    await session.commit()


@router.get("/wallet", response_model=WalletOut)
async def wallet(session: Session, user: CurrentUser):
    found = await session.get(Wallet, user.id)
    return WalletOut(balance=found.balance if found else Decimal("0.00"))
