"""The only way stock changes: lock the row, update it and write inventory_logs together."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import locked

from app.models import ChangeType, InventoryLog, ProductVariant, ReferenceType
from app.services import notifications


class InsufficientStock(Exception):
    def __init__(self, variant_id: int, available: int, requested: int):
        super().__init__(f"variant {variant_id}: {available} in stock, {requested} requested")
        self.variant_id = variant_id
        self.available = available


async def adjust_stock(
    session: AsyncSession,
    variant_id: int,
    change: int,
    change_type: ChangeType,
    reference_type: ReferenceType,
    reference_id: str | None = None,
    notes: str | None = None,
    created_by: int | None = None,
) -> InventoryLog:
    """Caller commits. SELECT ... FOR UPDATE makes concurrent changes wait their turn."""
    variant = await session.scalar(
        locked(select(ProductVariant).where(ProductVariant.id == variant_id))
    )
    if variant is None:
        raise LookupError(f"variant {variant_id} not found")
    previous = variant.stock_quantity
    new = previous + change
    if new < 0:
        raise InsufficientStock(variant_id, previous, -change)
    variant.stock_quantity = new
    log = InventoryLog(
        variant_id=variant_id,
        change_type=change_type,
        quantity_change=change,
        previous_quantity=previous,
        new_quantity=new,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
        created_by=created_by,
    )
    session.add(log)
    if previous == 0 and new > 0:
        await notifications.back_in_stock(session, variant)
    await session.flush()
    return log
