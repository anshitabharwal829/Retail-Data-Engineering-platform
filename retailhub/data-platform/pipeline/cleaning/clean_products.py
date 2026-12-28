"""Clean products: raw/products → processed/products, rejected/products (phase B5)."""

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule


class ProductsCleaner(BaseCleaner):
    dataset = "products"
    key_columns = ("product_id",)
    timestamp_columns = ("created_at", "updated_at")  # sale_start and sale_end may lie in the future
    encoding_columns = ("product_name", "brand", "category_name", "parent_category_name", "description")

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.encoding(), self.bad_timestamps(),
                self.negative(("price", "sale_price")),
                self.negative(("stock_quantity",), "R12", "NEGATIVE_STOCK"),
                self.other_allowed(), self.required()]
