/** The admin pages are lazy-loaded; load them once up front so tests time behaviour, not compilation. */
export function preloadAdminPages() {
  return Promise.all([
    import("@/pages/admin/Analytics"),
    import("@/pages/admin/Coupons"),
    import("@/pages/admin/CustomerDetail"),
    import("@/pages/admin/Customers"),
    import("@/pages/admin/DataPlatform"),
    import("@/pages/admin/PipelineMonitor"),
    import("@/pages/admin/Dashboard"),
    import("@/pages/admin/OrderDetail"),
    import("@/pages/admin/Orders"),
    import("@/pages/admin/ProductEditor"),
    import("@/pages/admin/Products"),
    import("@/pages/admin/Reports"),
  ]);
}
