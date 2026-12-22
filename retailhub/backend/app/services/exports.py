"""CSV exports of whole tables: what the data pipeline ingests.

Every table that has created_at can be cut by an IST date range, on created_at or
(for incremental loads) updated_at. Rows stream out in id order in batches, so a
big table never sits in memory.
"""

import csv
import io
import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import Table, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Base
from app.utils.time import ist_range

# Never leave the database, whatever the table
SECRET_COLUMNS = {"users": {"password_hash"}}
# Internal counters, not business data
NOT_EXPORTED = {"alembic_version", "order_sequences"}
BATCH = 1000


def exportable() -> dict[str, Table]:
    return {name: t for name, t in sorted(Base.metadata.tables.items()) if name not in NOT_EXPORTED}


def columns(table: Table) -> list:
    hidden = SECRET_COLUMNS.get(table.name, set())
    return [c for c in table.columns if c.name not in hidden]


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):  # stored as naive UTC
        return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


async def stream_csv(
    session: AsyncSession, table: Table, date_from: date | None, date_to: date | None, date_field: str
) -> AsyncIterator[str]:
    cols = columns(table)
    query = select(*cols)
    if date_from or date_to:
        field = table.columns[date_field]
        start, end = ist_range(date_from or date(2000, 1, 1), date_to or date(2100, 1, 1))
        query = query.where(field >= start, field < end)
    key = next(iter(table.primary_key.columns))
    query = query.order_by(key)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([c.name for c in cols])
    result = await session.stream(query.execution_options(yield_per=BATCH))
    async for rows in result.partitions(BATCH):
        for row in rows:
            writer.writerow([_cell(v) for v in row])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()  # the header, if there were no rows
