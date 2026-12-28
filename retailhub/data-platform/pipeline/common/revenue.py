"""R14, the revenue rule: the one definition of revenue in the pipeline (phase B7).

    Revenue = the sum of line_total (₹, after discounts, GST included) over order lines whose
    order_status is PLACED, SHIPPED or DELIVERED. CANCELLED and RETURNED lines are not revenue.

Every aggregation that computes revenue calls apply_revenue_filter(); none filters statuses
itself. CANCELLED and RETURNED orders are valid data, and the cleaning jobs (B5) keep them in
processed/: they count for other questions (cancellation rate, returns). This is a business
filter applied when revenue is aggregated, not a cleaning rule.

A refund_requested order maps to DELIVERED (the goods have not come back yet), so it is revenue
until it becomes RETURNED. See docs/data-dictionary.md (R14).
"""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

RULE_ID = "R14"
REVENUE_STATUSES = ("PLACED", "SHIPPED", "DELIVERED")
EXCLUDED_STATUSES = ("CANCELLED", "RETURNED")


def apply_revenue_filter(df: DataFrame) -> DataFrame:
    """Revenue rule (R14): include only orders with status in ('PLACED', 'SHIPPED', 'DELIVERED').
    Exclude CANCELLED and RETURNED from revenue calculations.

    Every aggregation that computes revenue MUST use this function.
    """
    return df.filter(F.col("order_status").isin(*REVENUE_STATUSES))


def is_revenue_status(status: str | None) -> bool:
    """The same rule for one value, in plain Python (used by the hand-calculation check)."""
    return status in REVENUE_STATUSES
