import { Activity, BarChart3, Database, FileDown, LayoutDashboard, type LucideIcon, Package, Shield, ShoppingBag, TicketPercent, Users } from "lucide-react";
import { Suspense } from "react";
import { NavLink, Outlet } from "react-router";

import { RouteErrorBoundary } from "@/components/layout/ErrorBoundary";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const LINKS: { to: string; label: string; end: boolean; icon: LucideIcon }[] = [
  { to: "/admin", label: "Dashboard", end: true, icon: LayoutDashboard },
  { to: "/admin/orders", label: "Orders", end: false, icon: ShoppingBag },
  { to: "/admin/products", label: "Products", end: false, icon: Package },
  { to: "/admin/customers", label: "Customers", end: false, icon: Users },
  { to: "/admin/coupons", label: "Coupons", end: false, icon: TicketPercent },
  { to: "/admin/analytics", label: "Analytics", end: false, icon: BarChart3 },
  { to: "/admin/data-platform", label: "Data platform", end: false, icon: Database },
  { to: "/admin/pipeline", label: "Pipeline", end: false, icon: Activity },
  { to: "/admin/reports", label: "Reports", end: false, icon: FileDown },
];

export function AdminLayout() {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-8 md:grid-cols-[220px_minmax(0,1fr)]">
      <nav aria-label="Admin" className="min-w-0 md:sticky md:top-36 md:self-start">
        <div className="rounded-2xl border border-border/70 bg-white p-3 shadow-card">
          <p className="mb-2 flex items-center gap-2 px-3 pt-1 text-xs font-bold uppercase tracking-wider text-slate-500">
            <Shield className="size-3.5 text-brand" aria-hidden /> Admin
          </p>
          <ul className="-mx-1 flex gap-1 overflow-x-auto px-1 md:mx-0 md:grid md:overflow-visible md:px-0">
            {LINKS.map(({ to, label, end, icon: Icon }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 whitespace-nowrap rounded-xl px-3 py-2.5 text-sm font-medium text-slate-600 transition-colors hover:bg-brand-50 hover:text-brand-800",
                      isActive && "bg-brand text-white shadow-sm hover:bg-brand hover:text-white",
                    )
                  }
                >
                  <Icon className="size-4" aria-hidden /> {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      </nav>
      <div className="min-w-0">
        <RouteErrorBoundary area="This admin page">
          <Suspense fallback={<LoadingRegion label="Loading the page"><Skeleton className="h-96" /></LoadingRegion>}>
            <Outlet />
          </Suspense>
        </RouteErrorBoundary>
      </div>
    </div>
  );
}
