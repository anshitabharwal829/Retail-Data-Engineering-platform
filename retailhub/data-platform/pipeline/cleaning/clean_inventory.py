"""Clean inventory: raw/inventory (and raw/inventory_legacy) → processed/inventory (phase B5).

The legacy file (data/dirty only) has the old layout: no warehouse_id, an extra last_counted_by.
It is mapped to today's layout (every legacy row was in the one warehouse, WH-001; the extra
column is dropped) and read with the current file. Where both hold the same variant and
warehouse, R08 keeps the later updated_at, and on a tie the current file.
"""

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule
from scripts.export_data import WAREHOUSE_ID


class InventoryCleaner(BaseCleaner):
    dataset = "inventory"
    key_columns = ("product_id", "variant_id")
    extra_inputs = {"inventory_legacy": {"warehouse_id": WAREHOUSE_ID}}

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.bad_timestamps(),
                self.negative(("stock_quantity", "low_stock_threshold"), "R12", "NEGATIVE_STOCK"),
                self.other_allowed(), self.required()]
