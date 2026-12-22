"""A CSV export "from the old order system", with timestamps in mixed formats.

The shop's own exports always write UTC ISO-8601 (2026-11-08T14:32:10Z). This file
is deliberately inconsistent, as exports from older tools often are, so the
pipeline has to detect and normalise each format (and the time zone it implies):

  2026-11-08T14:32:10Z        ISO, UTC
  2026-11-08T20:02:10+05:30   ISO with the IST offset
  2026-11-08 20:02:10         IST wall-clock time, no zone
  08/11/2026 20:02            DD/MM/YYYY (Indian), IST
  11/08/2026 08:02 PM         MM/DD/YYYY 12-hour (US style), IST
  08-Nov-2026 20:02           DD-Mon-YYYY, IST
  1794405130                  Unix epoch seconds (UTC)
"""

import csv
import random
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.models import Order, User
from app.utils.time import IST


def mixed(rng: random.Random, moment: datetime) -> str:
    local = moment + IST
    return rng.choice([
        moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        local.strftime("%Y-%m-%dT%H:%M:%S+05:30"),
        local.strftime("%Y-%m-%d %H:%M:%S"),
        local.strftime("%d/%m/%Y %H:%M"),
        local.strftime("%m/%d/%Y %I:%M %p"),
        local.strftime("%d-%b-%Y %H:%M"),
        str(int(moment.replace(tzinfo=UTC).timestamp())),
    ])


async def write_orders(session, rng: random.Random, path: Path, since: datetime) -> int:
    rows = (await session.execute(
        select(Order.order_number, User.email, Order.status, Order.payment_method, Order.total_amount, Order.created_at)
        .join(User, User.id == Order.user_id)
        .where(Order.created_at >= since)
        .order_by(Order.id)
    )).all()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["order_number", "customer_email", "status", "payment_method", "total_amount", "order_date"])
        for number, email, status, method, total, created in rows:
            writer.writerow([number, email, status.value, method.value, f"{total}", mixed(rng, created)])
    return len(rows)
