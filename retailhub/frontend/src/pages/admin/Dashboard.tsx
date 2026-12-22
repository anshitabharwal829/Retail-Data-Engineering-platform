import { AlertTriangle, IndianRupee, Percent, ShoppingBag, UserPlus } from "lucide-react";
import { Link } from "react-router";

import { useDashboard } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { ChartCard, RankedBars, RevenueChart, StatTile, StatusDonut, shortDay } from "@/components/admin/charts";
import { FormError } from "@/components/layout/FormField";
import { StatusBadge } from "@/components/order/StatusBadge";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatINR, timeAgo } from "@/lib/format";
import type { OrderStatus } from "@/types/order";

export default function AdminDashboard() {
  const dashboard = useDashboard();
  const d = dashboard.data;

  if (dashboard.isError) return <FormError message={errorMessage(dashboard.error)} />;
  if (!d) {
    return (
      <LoadingRegion label="Loading the dashboard">
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32" />)}</div>
        <Skeleton className="mt-6 h-80" />
      </LoadingRegion>
    );
  }

  const { today, yesterday } = d;
  const period = `${shortDay(d.date_from)} – ${shortDay(d.date_to)}`;

  return (
    <section>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold">Dashboard</h1>
          <p className="text-sm text-muted-foreground">Today so far, in IST. Cancelled and refunded orders are not counted as revenue.</p>
        </div>
        <Link to="/admin/analytics" className="text-sm font-medium text-brand hover:text-brand-800">More analytics →</Link>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Orders today" icon={ShoppingBag} value={String(today.orders)} current={today.orders} previous={yesterday.orders} />
        <StatTile label="Revenue today" icon={IndianRupee} value={formatINR(today.revenue)} current={Number(today.revenue)} previous={Number(yesterday.revenue)} />
        <StatTile label="New customers" icon={UserPlus} value={String(today.new_customers)} current={today.new_customers} previous={yesterday.new_customers} />
        <StatTile
          label="Cart conversion"
          icon={Percent}
          value={today.cart_conversion === null ? "—" : `${today.cart_conversion}%`}
          current={today.cart_conversion ?? undefined}
          previous={today.cart_conversion === null ? undefined : (yesterday.cart_conversion ?? 0)}
        />
      </div>
      <p className="mt-2 text-xs text-muted-foreground">Cart conversion: of the carts started today, the share that became an order ({today.carts_started} started).</p>

      <ChartCard title="Revenue, last 30 days" description={period} className="mt-6">
        <RevenueChart data={d.revenue_by_day} />
      </ChartCard>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Top products" description={`By units sold, ${period}`}>
          <RankedBars
            data={d.top_products.map((p) => ({ label: p.name, value: p.units, detail: formatINR(p.revenue) }))}
            valueLabel="Units"
            format={(v) => `${v} sold`}
          />
        </ChartCard>
        <ChartCard title="Orders by status" description={period}>
          <StatusDonut counts={d.status_counts} />
        </ChartCard>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard
          title="Low stock"
          description="Variants at or below their alert level"
          action={<Link to="/admin/products?low_stock=true" className="text-xs font-medium text-brand hover:text-brand-800">All low stock →</Link>}
        >
          {d.low_stock.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">Everything is well stocked.</p>
          ) : (
            <ul className="divide-y divide-border text-sm">
              {d.low_stock.map((v) => (
                <li key={v.variant_id} className="flex items-center gap-3 py-2.5">
                  <AlertTriangle className={v.stock === 0 ? "size-4 text-danger" : "size-4 text-warning"} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <Link to={`/admin/products/${v.product_id}`} className="block truncate font-medium hover:text-brand">{v.product_name}</Link>
                    <p className="text-xs text-muted-foreground">{v.variant_name} · {v.sku}</p>
                  </div>
                  <span className={v.stock === 0 ? "font-semibold text-danger" : "font-semibold text-warning"}>
                    {v.stock === 0 ? "Out of stock" : `${v.stock} left`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </ChartCard>

        <ChartCard
          title="Recent orders"
          action={<Link to="/admin/orders" className="text-xs font-medium text-brand hover:text-brand-800">All orders →</Link>}
        >
          {d.recent_orders.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">No orders yet.</p>
          ) : (
            <ul className="divide-y divide-border text-sm">
              {d.recent_orders.map((o) => (
                <li key={o.order_number} className="flex items-center gap-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <Link to={`/admin/orders/${o.order_number}`} className="font-semibold text-brand hover:text-brand-800">{o.order_number}</Link>
                    <p className="truncate text-xs text-muted-foreground">{o.customer_name} · {timeAgo(o.created_at)}</p>
                  </div>
                  <StatusBadge status={o.status as OrderStatus} />
                  <span className="w-24 text-right font-semibold tabular-nums">{formatINR(o.total_amount)}</span>
                </li>
              ))}
            </ul>
          )}
        </ChartCard>
      </div>
    </section>
  );
}
