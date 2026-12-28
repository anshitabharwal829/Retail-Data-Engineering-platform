"""Cleaning jobs: raw → processed and rejected, one per dataset (phase B5)."""

from pipeline.cleaning.base_cleaner import BaseCleaner, CleanResult, Rule
from pipeline.cleaning.clean_customers import CustomersCleaner
from pipeline.cleaning.clean_events import EventsCleaner
from pipeline.cleaning.clean_inventory import InventoryCleaner
from pipeline.cleaning.clean_orders import OrdersCleaner
from pipeline.cleaning.clean_payments import PaymentsCleaner
from pipeline.cleaning.clean_products import ProductsCleaner

# In this order: no job depends on another's output (R02 looks keys up in raw), but reading the
# small reference datasets first keeps the log in a natural order.
CLEANERS: dict[str, type[BaseCleaner]] = {
    cleaner.dataset: cleaner
    for cleaner in (CustomersCleaner, ProductsCleaner, InventoryCleaner, OrdersCleaner, PaymentsCleaner, EventsCleaner)
}

__all__ = ["CLEANERS", "BaseCleaner", "CleanResult", "Rule"]
