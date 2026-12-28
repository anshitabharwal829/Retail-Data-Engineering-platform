"""Clean payments: raw/payments → processed/payments, rejected/payments (phase B5).

A payment has no quantity or unit price to rebuild a missing amount from, so R09 rejects it
(taking the order's total would need a join with orders: phase B6 can do that).
"""

from pyspark.sql import functions as F

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule
from pipeline.common import cleaning_rules as rules


class PaymentsCleaner(BaseCleaner):
    dataset = "payments"
    key_columns = ("payment_id", "order_id")
    timestamp_columns = ("payment_timestamp", "updated_at")
    references = {"order_id": ("orders", "order_id")}

    def missing_amount(self) -> Rule:
        what = F.when(F.col("amount").isNull(), F.lit("missing")).otherwise(F.lit("zero"))
        return Rule("R09", rules.MISSING_AMOUNT, rules.amount_missing_col(self.typed("amount")),
                    F.concat(F.lit("amount is "), what, F.lit(" (a payment amount cannot be recalculated)")))

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.orphans(), self.bad_timestamps(),
                self.allowed("payment_status", "R06", "INVALID_STATUS"), self.negative(("amount",)),
                self.missing_amount(), self.other_allowed(exclude=("payment_status",)), self.required()]
