"""The shared cleaning rules, on their own, and the Spark versions against the Python ones."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, LongType, StringType, StructField, StructType

from pipeline.common.cleaning_rules import (
    MISSING_AMOUNT,
    NEGATIVE_AMOUNT,
    amount_missing_col,
    detect_mojibake,
    is_valid_timestamp,
    mojibake_col,
    rebuilt_amount_col,
    standardize_city,
    standardize_city_col,
    validate_amount,
)
from pipeline.common.reconciliation import Reconciliation, ReconciliationError

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
CITY_CASES = [
    ("delhi", "Delhi"), ("DELHI", "Delhi"), ("  New   Delhi ", "Delhi"), ("NEW DELHI", "Delhi"),
    ("bangalore", "Bengaluru"), ("BENGALURU", "Bengaluru"), ("bombay", "Mumbai"), ("Gurgaon", "Gurugram"),
    ("THIRUVANANTHAPURAM", "Thiruvananthapuram"), ("navi mumbai", "Navi Mumbai"), ("", None), ("   ", None), (None, None),
]


@pytest.mark.parametrize(("raw", "expected"), CITY_CASES)
def test_standardize_city(raw: str | None, expected: str | None) -> None:
    assert standardize_city(raw) == expected


def test_city_spark_matches_python(spark: SparkSession) -> None:
    df = spark.createDataFrame([(raw,) for raw, _ in CITY_CASES], StructType([StructField("city", StringType())]))
    assert [row[0] for row in df.select(standardize_city_col(F.col("city"))).collect()] == [e for _, e in CITY_CASES]


@pytest.mark.parametrize(("ts", "valid"), [
    (datetime(2026, 12, 20, 10, 0, tzinfo=UTC), True),
    (datetime(2025, 1, 1, tzinfo=UTC), True),
    (datetime(1970, 1, 1, tzinfo=UTC), False),  # epoch zero
    (datetime(1970, 6, 3, 4, 5, tzinfo=UTC), False),
    (datetime(2024, 12, 31, 23, 59, tzinfo=UTC), False),  # before the shop existed
    (datetime(2099, 3, 1, tzinfo=UTC), False),  # the future
    (datetime(2026, 12, 28, 12, 1, tzinfo=UTC), False),  # a minute after the run
    (datetime(2026, 12, 20), True),  # naive means UTC
    (None, False),
])
def test_is_valid_timestamp(ts: datetime | None, valid: bool) -> None:
    assert is_valid_timestamp(ts, NOW) is valid


@pytest.mark.parametrize(("text", "damaged"), [
    ("Pune", False), ("Puné", False), ("Zürich Café", False), ("Mumbai – Andheri", False), ("", False), (None, False),
    ("PunÃ©", True), ("ZÃ¼rich", True), ("Itâ€™s", True), ("Pun\ufffd", True), ("Pun\udce9", True),
])
def test_detect_mojibake(text: str | None, damaged: bool) -> None:
    assert detect_mojibake(text) is damaged


def test_mojibake_spark_matches_python(spark: SparkSession) -> None:
    texts = ["Pune", "Puné", "PunÃ©", "ZÃ¼rich", "Itâ€™s", "Pun\ufffd", "Mumbai – Andheri", None]
    df = spark.createDataFrame([(t,) for t in texts], StructType([StructField("t", StringType())]))
    assert [row[0] for row in df.select(mojibake_col(F.col("t"))).collect()] == [detect_mojibake(t) for t in texts]


# --- R09 -----------------------------------------------------------------------------------------

def test_r09_keeps_a_present_amount() -> None:
    assert validate_amount(Decimal("610.20"), 2, Decimal("339.00"), Decimal("33.90")) == (Decimal("610.20"), False, None)


@pytest.mark.parametrize("amount", [None, Decimal("0"), Decimal("0.00")])
def test_r09_recalculates_missing_or_zero(amount: Decimal | None) -> None:
    assert validate_amount(amount, 2, Decimal("339.00"), Decimal("33.90")) == (Decimal("610.20"), True, None)


@pytest.mark.parametrize(("quantity", "unit_price", "discount"), [
    (2, None, Decimal("0")),  # the price is lost too: nothing to rebuild from
    (None, Decimal("339.00"), Decimal("0")),
    (0, Decimal("339.00"), Decimal("0")),
    (2, Decimal("339.00"), None),
    (2, Decimal("50.00"), Decimal("50.00")),  # rebuilds to 0: still missing, never silently 0
])
def test_r09_rejects_when_it_cannot_recalculate(quantity: int | None, unit_price: Decimal | None, discount: Decimal | None) -> None:
    assert validate_amount(None, quantity, unit_price, discount) == (None, False, MISSING_AMOUNT)


def test_r04_rejects_a_negative_amount() -> None:
    assert validate_amount(Decimal("-5.00"), 1, Decimal("5.00")) == (None, False, NEGATIVE_AMOUNT)


def test_r09_spark_matches_python(spark: SparkSession) -> None:
    cases = [(Decimal("610.20"), 2, Decimal("339.00"), Decimal("33.90")), (None, 2, Decimal("339.00"), Decimal("33.90")),
             (Decimal("0.00"), 3, Decimal("99.99"), Decimal("0.00")), (None, 2, None, Decimal("0.00")),
             (None, 0, Decimal("10.00"), Decimal("0.00")), (None, 2, Decimal("50.00"), Decimal("50.00"))]
    schema = StructType([StructField("amount", DecimalType(12, 2)), StructField("quantity", LongType()),
                         StructField("unit_price", DecimalType(12, 2)), StructField("discount", DecimalType(12, 2))])
    df = spark.createDataFrame(cases, schema)
    missing = amount_missing_col(F.col("amount"))
    rebuilt = rebuilt_amount_col(F.col("quantity"), F.col("unit_price"), F.col("discount"))
    got = df.select(F.when(missing, rebuilt).otherwise(F.col("amount")).alias("a"), missing.alias("r"),
                    (missing & rebuilt.isNull()).alias("reject")).collect()
    for row, case in zip(got, cases, strict=True):
        amount, recalculated, reason = validate_amount(*case)
        assert (row["a"], bool(row["r"]) and not row["reject"], row["reject"]) == (amount, recalculated, reason == MISSING_AMOUNT)


# --- reconciliation ------------------------------------------------------------------------------

def test_reconciliation_balances() -> None:
    r = Reconciliation("orders", 21_179, 20_201, 567, 411).check()
    assert r.balanced
    box = r.render()
    assert "clean_orders Reconciliation" in box and "20,201 + 567 + 411" in box and "= 21,179 ✓" in box


def test_reconciliation_fails_when_a_row_is_lost() -> None:
    with pytest.raises(ReconciliationError, match="1 unaccounted"):
        Reconciliation("orders", 1_000, 990, 5, 4).check()
