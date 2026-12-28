"""Cleaning rules shared by the jobs, so every dataset applies them the same way (phase B5).

Each rule comes twice: a plain Python function (the definition, easy to test and to read) and a
Spark column expression that the jobs use, so the rule runs inside Spark's engine instead of row
by row in Python. pipeline/tests/test_cleaning_rules.py checks that the two give the same answers.

The rules are R01-R12 in docs/data-dictionary.md, plus the technical checks ENC01 and SCH01-SCH03.
"""

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from pyspark.sql import Column
from pyspark.sql import functions as F

from pipeline.common.profiling import _MOJIBAKE

# --- R10: city names ---------------------------------------------------------------------------
# What the data really holds (checked on 2026-12-28: 89 customer and 92 shipping spellings of 39
# cities) is only casing: "delhi", "DELHI", "Delhi". Title Case fixes those. The aliases below are
# the older or alternative names of those same 39 cities, so a source that uses them still lands
# on the spelling the data already uses (Bengaluru, not Bangalore). Keys are lower case.
CITY_ALIASES = {
    "new delhi": "Delhi",
    "delhi ncr": "Delhi",
    "bangalore": "Bengaluru",
    "bengalooru": "Bengaluru",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "calcutta": "Kolkata",
    "gurgaon": "Gurugram",
    "mysore": "Mysuru",
    "cochin": "Kochi",
    "trivandrum": "Thiruvananthapuram",
    "baroda": "Vadodara",
    "vizag": "Visakhapatnam",
    "poona": "Pune",
    "panjim": "Panaji",
    "benares": "Varanasi",
    "banaras": "Varanasi",
}


def _title(text: str) -> str:
    """Title Case the way Spark's initcap does it: first letter of each space-separated word upper, the rest lower."""
    return " ".join(word[:1].upper() + word[1:].lower() for word in text.split(" "))


def standardize_city(value: str | None) -> str | None:
    """Trim, collapse inner spaces, map known aliases, else Title Case. Empty becomes None."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", value).strip()
    if not text:
        return None
    return CITY_ALIASES.get(text.lower(), _title(text))


def standardize_city_col(column: Column) -> Column:
    text = F.trim(F.regexp_replace(column, r"\s+", " "))
    aliases = F.create_map(*[F.lit(part) for pair in CITY_ALIASES.items() for part in pair])
    return F.when(text.isNull() | (text == ""), F.lit(None).cast("string")).otherwise(
        F.coalesce(aliases[F.lower(text)], F.initcap(text)))


# --- R07: timestamps inside the shop's life ------------------------------------------------------
EARLIEST = datetime(2025, 1, 1, tzinfo=UTC)  # the oldest sign-ups in the simulated history are from 2025


def is_valid_timestamp(ts: datetime | None, now: datetime | None = None) -> bool:
    """False for missing values, anything before 2025 (epoch zero, 1970) and anything in the future (2099)."""
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return EARLIEST <= ts <= (now or datetime.now(UTC))


def timestamp_out_of_range_col(column: Column, now: datetime) -> Column:
    """True when a (typed, non-null) timestamp is outside [EARLIEST, now]. NULL stays NULL: other rules handle it."""
    return (column < F.lit(EARLIEST)) | (column > F.lit(now))


# --- ENC01: encoding damage ----------------------------------------------------------------------
REPLACEMENT = "\ufffd"  # what a UTF-8 reader puts where bytes were not UTF-8
MOJIBAKE_PATTERN = _MOJIBAKE.pattern + "|" + REPLACEMENT


def detect_mojibake(text: str | None) -> bool:
    """True for UTF-8 read as Windows-1252 ("PunÃ©") and for bytes that were not UTF-8 at all."""
    if not text:
        return False
    return REPLACEMENT in text or _MOJIBAKE.search(text) is not None or re.search("[\udc80-\udcff]", text) is not None


def mojibake_col(column: Column) -> Column:
    """Any encoding damage, repairable or not."""
    return F.coalesce(column.rlike(MOJIBAKE_PATTERN), F.lit(False))


def repairable_mojibake_col(column: Column) -> Column:
    """UTF-8 read as Windows-1252 ("PunÃ©"): encoding it back gives the original bytes. U+FFFD is not:
    the bytes it replaced are gone."""
    return F.coalesce(column.rlike(_MOJIBAKE.pattern), F.lit(False))


# --- R04 and R09: amounts ------------------------------------------------------------------------
CENT = Decimal("0.01")
NEGATIVE_AMOUNT = "NEGATIVE_AMOUNT"
MISSING_AMOUNT = "MISSING_AMOUNT"


def validate_amount(amount: Decimal | None, quantity: int | None, unit_price: Decimal | None,
                    discount: Decimal | None = Decimal("0")) -> tuple[Decimal | None, bool, str | None]:
    """R04 and R09 for an order line. Returns (amount, was_recalculated, reject_code or None).

    A present, positive amount is kept. A missing or zero one (no line in this shop costs ₹0) is
    rebuilt as quantity × (unit_price − discount) when those are known and give more than zero;
    otherwise the row is rejected. A missing amount never becomes 0.
    """
    if amount is not None and amount < 0:
        return None, False, NEGATIVE_AMOUNT
    if amount is not None and amount != 0:
        return amount, False, None
    if quantity is None or quantity <= 0 or unit_price is None or discount is None:
        return None, False, MISSING_AMOUNT
    rebuilt = (Decimal(quantity) * (unit_price - discount)).quantize(CENT, ROUND_HALF_UP)
    if rebuilt <= 0:
        return None, False, MISSING_AMOUNT
    return rebuilt, True, None


def amount_missing_col(amount: Column) -> Column:
    """R09 applies: the amount is missing or zero."""
    return amount.isNull() | (amount == 0)


def rebuilt_amount_col(quantity: Column, unit_price: Column, discount: Column) -> Column:
    """quantity × (unit_price − discount), rounded to paise; NULL if it cannot be worked out or is not positive."""
    rebuilt = F.round((quantity * (unit_price - discount)).cast("decimal(14,2)"), 2).cast("decimal(12,2)")
    return F.when((quantity > 0) & (rebuilt > 0), rebuilt)
