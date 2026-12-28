"""Clean customers: raw/customers → processed/customers, rejected/customers (phase B5)."""

from pyspark.sql import functions as F

from pipeline.cleaning.base_cleaner import BaseCleaner, Rule
from scripts.verify_exports import REAL_EMAIL_DOMAINS  # the same list the export rewrites (R11)


class CustomersCleaner(BaseCleaner):
    dataset = "customers"
    key_columns = ("customer_id",)
    timestamp_columns = ("created_at", "updated_at")
    encoding_columns = ("customer_name", "city", "state")
    city_columns = ("city",)
    byte_safe = True  # the dirty file has cities in raw Latin-1 bytes: read them as bytes to recover them

    def real_email(self) -> Rule:
        """R11, checked again: the export should already have rewritten these to example.com."""
        domain = F.lower(F.substring_index(F.col("email"), "@", -1))
        return Rule("R11", "REAL_EMAIL_DOMAIN", domain.isin(*sorted(REAL_EMAIL_DOMAINS)),
                    F.concat(F.lit("email uses a real mail provider: "), domain))

    def rules(self) -> list[Rule]:
        return [self.malformed(), self.null_keys(), self.bad_types(), self.encoding(), self.bad_timestamps(),
                self.real_email(), self.other_allowed(), self.required()]
