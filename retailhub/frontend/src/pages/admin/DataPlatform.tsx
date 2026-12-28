import type { UseQueryResult } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, CreditCard, IndianRupee, Receipt, ShoppingBag, XCircle } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";

import { errorMessage } from "@/api/client";
import {
  useLakeAlerts,
  useLakeDaily,
  useLakeMonthly,
  useLakePayments,
  useLakeTopCustomers,
  useLakeTopProducts,
  usePipelineStatus,
} from "@/api/lake";
import { ChartCard, MonthlyRevenueChart, RankedBars, RevenueChart, StatTile } from "@/components/admin/charts";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatCount, formatDuration, formatINR, formatIST, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { LakeMonth, PipelineStatus } from "@/types/lake";

const NO_DATA = "No data yet: run the pipeline (python -m pipeline --all).";
const METHOD_LABELS: Record<string, string> = { UPI: "UPI", CARD: "Card", COD: "Cash on delivery", WALLET: "Wallet" };

/** One section's own loading, error and empty states: a failing API blanks only its own card. */
export function Section<T>({ query, title, description, action, height = 240, isEmpty, empty = NO_DATA, className, children }: {
  query: UseQueryResult<T>;
  title: string;
  description?: string;
  action?: ReactNode;
  height?: number;
  isEmpty?: (data: T) => boolean;
  empty?: string;
  className?: string;
  children: (data: T) => ReactNode;
}) {
  let body: ReactNode;
  if (query.isPending) {
    body = <LoadingRegion label={`Loading ${title.toLowerCase()}`}><Skeleton style={{ height }} className="w-full rounded-xl" /></LoadingRegion>;
  } else if (query.isError) {
    body = (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-xl bg-red-50 px-4 py-8 text-center text-sm text-danger">
        <p><XCircle className="mr-1 inline size-4" aria-hidden />Could not load {title.toLowerCase()}: {errorMessage(query.error)}</p>
        <Button size="sm" variant="outline" onClick={() => void query.refetch()}>Try again</Button>
      </div>
    );
  } else if ((isEmpty ?? ((d: T) => Array.isArray(d) && d.length === 0))(query.data)) {
    body = <p className="py-10 text-center text-sm text-muted-foreground">{empty}</p>;
  } else {
    body = children(query.data);
  }
  return <ChartCard title={title} description={description} action={action} className={className}>{body}</ChartCard>;
}

function monthName(m: Pick<LakeMonth, "year" | "month">): string {
  return new Date(Date.UTC(m.year, m.month - 1, 1)).toLocaleDateString("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });
}

function KeyMetrics() {
  const monthly = useLakeMonthly();
  const payments = useLakePayments();
  if (monthly.isPending || payments.isPending) {
    return (
      <LoadingRegion label="Loading key metrics">
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      </LoadingRegion>
    );
  }
  if (monthly.isError) {
    return <p role="alert" className="rounded-2xl bg-red-50 p-4 text-sm text-danger">Could not load the key metrics: {errorMessage(monthly.error)}</p>;
  }
  const months = monthly.data;
  if (months.length === 0) return <p className="rounded-2xl border border-border/70 bg-white p-5 text-sm text-muted-foreground">{NO_DATA}</p>;
  const revenue = months.reduce((sum, m) => sum + m.revenue, 0);
  const orders = months.reduce((sum, m) => sum + m.orders, 0);
  const [previous, latest] = [months.at(-2), months.at(-1)];
  const compare = latest ? `${monthName(latest).split(" ")[0]} vs ${previous ? monthName(previous).split(" ")[0] : "–"}` : "";
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatTile label="Total revenue" value={formatINR(revenue)} icon={IndianRupee} current={latest?.revenue} previous={previous?.revenue}
        compareLabel={compare} />
      <StatTile label="Total orders" value={formatCount(orders)} icon={ShoppingBag} current={latest?.orders} previous={previous?.orders}
        compareLabel={compare} />
      <StatTile label="Average order value" value={formatINR(orders ? Math.round((revenue / orders) * 100) / 100 : 0)} icon={Receipt} />
      <StatTile label="Payment success rate"
        value={payments.isError ? "–" : formatPercent(payments.data.success_rate)} icon={CreditCard} />
    </div>
  );
}

function RevenueTrend() {
  const [view, setView] = useState<"daily" | "monthly">("daily");
  const daily = useLakeDaily(90);
  const monthly = useLakeMonthly();
  const toggle = (
    <div role="group" aria-label="Revenue view" className="flex gap-1 rounded-xl bg-slate-100 p-1">
      {(["daily", "monthly"] as const).map((v) => (
        <button key={v} type="button" aria-pressed={view === v} onClick={() => setView(v)}
          className={cn("rounded-lg px-3 py-1 text-sm font-medium capitalize", view === v ? "bg-white text-brand shadow-sm" : "text-slate-600 hover:text-ink")}>
          {v}
        </button>
      ))}
    </div>
  );
  return view === "daily" ? (
    <Section query={daily} title="Revenue trend" description="Revenue per IST day, the last 90 days of the data (R14: placed, shipped, delivered)" action={toggle} height={260}>
      {(days) => <RevenueChart data={days.map((d) => ({ date: d.date, revenue: String(d.revenue), orders: d.orders }))} />}
    </Section>
  ) : (
    <Section query={monthly} title="Revenue trend" description="Revenue per month, with the change from the month before" action={toggle} height={260}>
      {(months) => <MonthlyRevenueChart data={months.map((m) => ({ label: monthName(m), revenue: m.revenue, orders: m.orders, growth: m.growth_pct }))} />}
    </Section>
  );
}

function PipelineRow({ status }: { status: PipelineStatus }) {
  if (!status.available) return <p className="py-6 text-center text-sm text-muted-foreground">{status.message}</p>;
  const ok = status.status === "SUCCESS";
  const facts: [string, ReactNode][] = [
    ["Last run", <span className="font-mono text-xs">{status.run_id}</span>],
    ["Finished", formatIST(status.finished_at)],
    ["Duration", formatDuration(status.duration)],
    ["Mode", status.mode],
    ["Records processed", formatCount(status.records_processed)],
    ["Rejected", formatCount(status.rejected)],
    ["Checks passed", `${status.checks_passed}/${status.checks_total}`],
    ["Revenue", status.revenue === null ? "–" : formatINR(status.revenue)],
  ];
  return (
    <div>
      <p className={cn("mb-4 inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold", ok ? "bg-green-50 text-success" : "bg-red-50 text-danger")}>
        {ok ? <CheckCircle2 className="size-4" aria-hidden /> : <XCircle className="size-4" aria-hidden />} {status.status}
      </p>
      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        {facts.map(([label, value]) => (
          <div key={label}><dt className="text-xs text-muted-foreground">{label}</dt><dd className="font-medium tabular-nums">{value}</dd></div>
        ))}
      </dl>
      {status.warnings.length > 0 && (
        <p className="mt-3 text-xs text-warning"><AlertTriangle className="mr-1 inline size-3.5" aria-hidden />Warnings: {status.warnings.join(", ")}</p>
      )}
      {status.error && <p role="alert" className="mt-3 text-sm text-danger">{status.error}</p>}
    </div>
  );
}

export default function DataPlatform() {
  const products = useLakeTopProducts("revenue", 10);
  const customers = useLakeTopCustomers(10);
  const payments = useLakePayments();
  const alerts = useLakeAlerts();
  const pipeline = usePipelineStatus();

  return (
    <section>
      <h1 className="mb-1 text-3xl font-bold">Data platform</h1>
      <p className="mb-6 text-sm text-muted-foreground">
        Read from the data lake's Gold layer with DuckDB: the numbers as of the last pipeline run, not live from the shop's database.
        Revenue counts placed, shipped and delivered orders (rule R14). Days are IST days.
      </p>

      <div className="grid gap-6">
        <KeyMetrics />
        <RevenueTrend />

        <div className="grid gap-6 xl:grid-cols-2">
          <Section query={products} title="Top 10 products by revenue" height={420}>
            {(rows) => <RankedBars data={rows.map((p) => ({ label: p.product_name, value: p.revenue, detail: `${formatCount(p.quantity)} sold · ${p.category}` }))} />}
          </Section>
          <Section query={customers} title="Top 10 customers by spend" height={420}>
            {(rows) => (
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-muted-foreground"><tr><th className="pb-2 font-medium">Customer</th><th className="pb-2 font-medium">City</th><th className="pb-2 text-right font-medium">Orders</th><th className="pb-2 text-right font-medium">Spend</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {rows.map((c) => (
                    <tr key={c.customer_id}>
                      <td className="py-2"><Link to={`/admin/customers/${c.customer_id}`} className="font-medium hover:text-brand">{c.customer_name}</Link></td>
                      <td className="py-2 text-muted-foreground">{c.city ?? "–"}</td>
                      <td className="py-2 text-right tabular-nums">{formatCount(c.order_count)}</td>
                      <td className="py-2 text-right font-semibold tabular-nums">{formatINR(c.total_spend)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Section>
        </div>

        <div className="grid gap-6 xl:grid-cols-2">
          <Section query={payments} title="Payment methods" description="Every payment attempt: volume and how often it succeeds"
            isEmpty={(p) => p.total === 0}>
            {(p) => (
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-muted-foreground"><tr><th className="pb-2 font-medium">Method</th><th className="pb-2 text-right font-medium">Attempts</th><th className="pb-2 font-medium">Success rate</th><th className="pb-2 text-right font-medium">Failed</th></tr></thead>
                <tbody className="divide-y divide-border">
                  {p.by_method.map((m) => (
                    <tr key={m.method}>
                      <td className="py-2 font-medium">{METHOD_LABELS[m.method] ?? m.method}</td>
                      <td className="py-2 text-right tabular-nums">{formatCount(m.total)} <span className="text-xs text-muted-foreground">({formatPercent(p.total ? m.total / p.total : null, 0)})</span></td>
                      <td className="py-2">
                        <div className="flex items-center gap-2">
                          <div className="h-2 flex-1 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-brand" style={{ width: `${(m.success_rate ?? 0) * 100}%` }} /></div>
                          <span className="w-16 text-right tabular-nums">{formatPercent(m.success_rate)}</span>
                        </div>
                      </td>
                      <td className="py-2 text-right tabular-nums">{formatPercent(m.failure_rate)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="border-t border-border text-xs text-muted-foreground">
                  <tr><td className="pt-2">All</td><td className="pt-2 text-right tabular-nums">{formatCount(p.total)}</td><td className="pt-2 text-right">{formatPercent(p.success_rate)}</td><td className="pt-2 text-right">{formatPercent(p.failure_rate)}</td></tr>
                </tfoot>
              </table>
            )}
          </Section>
          <Section query={alerts} title="Inventory alerts" description="Stock at or below 10, emptiest first" empty="No stock alerts: every shelf is above the threshold.">
            {(rows) => (
              <ul className="max-h-80 divide-y divide-border overflow-auto text-sm">
                {rows.map((a) => (
                  <li key={`${a.variant_id}-${a.warehouse_id}`} className="flex items-center gap-3 py-2.5">
                    <AlertTriangle className={a.stock_quantity === 0 ? "size-4 text-danger" : "size-4 text-warning"} aria-hidden />
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">{a.product_name}</p>
                      <p className="text-xs text-muted-foreground">{a.sku} · {a.category} · {a.warehouse_id}</p>
                    </div>
                    <span className={a.stock_quantity === 0 ? "font-semibold text-danger" : "font-semibold text-warning"}>
                      {a.alert_level === "OUT_OF_STOCK" ? "Out of stock" : `${a.stock_quantity} left`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </div>

        <Section query={pipeline} title="Pipeline status" isEmpty={() => false} height={120}
          action={<Link to="/admin/pipeline" className="text-xs font-medium text-brand hover:text-brand-800">Pipeline monitor →</Link>}>
          {(status) => <PipelineRow status={status} />}
        </Section>
      </div>
    </section>
  );
}

