"""Clean order lines: raw/orders → processed/orders, rejected/orders (phase B5).

R09 is the rule that matters most here: a missing or zero line_total is rebuilt as
quantity × (unit_price − discount_per_unit) and flagged amount_recalculated = true. When it cannot
be rebuilt (unit_price is missing too), the line is rejected as MISSING_AMOUNT. It never becomes 0.
"""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule
from pipeline.common import cleaning_rules as rules


class OrdersCleaner(BaseCleaner):
    dataset = "orders"
    key_columns = ("order_id", "line_no", "customer_id", "product_id")
    timestamp_columns = ("order_timestamp", "updated_at")
    city_columns = ("shipping_city",)
    references = {"customer_id": ("customers", "customer_id"), "product_id": ("products", "product_id")}
    recoverable = ("line_total",)

    def rebuilt(self) -> Column:
        return rules.rebuilt_amount_col(self.typed("quantity"), self.typed("unit_price"), self.typed("discount_per_unit"))

    def missing(self) -> Column:
        return rules.amount_missing_col(self.typed("line_total"))

    def bad_quantity(self) -> Rule:
        quantity = self.typed("quantity")
        return Rule("R03", "BAD_QUANTITY", quantity.isNull() | (quantity <= 0),
                    F.concat(F.lit("quantity is not a positive integer: "), F.coalesce(F.col("quantity"), F.lit("missing"))))

    def missing_amount(self) -> Rule:
        what = F.when(F.col("line_total").isNull(), F.lit("missing")).otherwise(F.lit("zero"))
        return Rule("R09", rules.MISSING_AMOUNT, self.missing() & self.rebuilt().isNull(),
                    F.concat(F.lit("line_total is "), what,
                             F.lit(" and cannot be recalculated from quantity × (unit_price − discount_per_unit)")))

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.orphans(), self.bad_timestamps(),
                self.allowed("order_status", "R05", "INVALID_STATUS"), self.bad_quantity(),
                self.negative(("unit_price", "discount_per_unit", "line_total")), self.missing_amount(),
                self.other_allowed(exclude=("order_status",)), self.required()]

    def valid_columns(self) -> list[Column]:
        columns = super().valid_columns()
        at = self.columns.index("line_total")
        columns[at] = F.when(self.missing(), self.rebuilt()).otherwise(self.typed("line_total")).alias("line_total")
        return [*columns, self.missing().alias("amount_recalculated")]

    def recalculated(self, valid: DataFrame) -> int:
        return valid.where(F.col("amount_recalculated")).count()
