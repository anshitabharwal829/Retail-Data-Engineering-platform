import { IndianRupee, MousePointerClick, Receipt, SearchX, ShoppingBag, ShoppingCart, Search as SearchIcon, Target } from "lucide-react";
import { type FormEvent } from "react";
import { useSearchParams } from "react-router";

import { useAnalytics } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { ChartCard, RankedBars, RevenueChart, StatTile, shortDay } from "@/components/admin/charts";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { formatINR, formatIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { SearchAnalytics } from "@/types/admin";

const METHOD_LABELS: Record<string, string> = { cod: "Cash on delivery", upi: "UPI", card_mock: "Card", wallet_mock: "Wallet" };

const istDay = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });

/** Today's date in IST as YYYY-MM-DD, moved by `offset` days. */
export function istDate(offsetDays = 0, now = Date.now()): string {
  return istDay.format(new Date(now + offsetDays * 86_400_000));
}

const PRESETS = [
  { label: "7 days", days: 7 },
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
  { label: "1 year", days: 365 },
];

export default function AdminAnalytics() {
  const [params, setParams] = useSearchParams();
  const dateTo = params.get("date_to") ?? istDate();
  const dateFrom = params.get("date_from") ?? istDate(-29);
  const analytics = useAnalytics(dateFrom, dateTo);
  const a = analytics.data;

  function pick(from: string, to: string) {
    setParams({ date_from: from, date_to: to });
  }

  function custom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    pick(String(f.get("from")), String(f.get("to")));
  }

  const preset = PRESETS.find((p) => dateTo === istDate() && dateFrom === istDate(1 - p.days));
  const aov = a && a.totals.orders ? Number(a.totals.revenue) / a.totals.orders : 0;
  const cart = a?.cart_outcomes;

  return (
    <section>
      <h1 className="mb-1 text-3xl font-bold">Analytics</h1>
      <p className="mb-6 text-sm text-muted-foreground">Days are IST days. Revenue leaves out cancelled and refunded orders.</p>

      {/* Filters: one row, above every chart */}
      <div className="mb-6 flex flex-wrap items-end gap-3 rounded-2xl border border-border/70 bg-white p-4 shadow-card">
        <div role="group" aria-label="Quick ranges" className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1">
          {PRESETS.map((p) => (
            <button
              key={p.days}
              type="button"
              aria-pressed={preset === p}
              onClick={() => pick(istDate(1 - p.days), istDate())}
              className={cn("rounded-lg px-3 py-1.5 text-sm font-medium transition-colors", preset === p ? "bg-white text-brand shadow-sm" : "text-slate-600 hover:text-ink")}
            >
              {p.label}
            </button>
          ))}
        </div>
        <form onSubmit={custom} key={`${dateFrom}-${dateTo}`} className="flex flex-wrap items-end gap-3">
          <div className="grid gap-1">
            <label htmlFor="from" className="text-xs font-medium">From</label>
            <Input id="from" name="from" type="date" required defaultValue={dateFrom} max={istDate()} className="h-10" />
          </div>
          <div className="grid gap-1">
            <label htmlFor="to" className="text-xs font-medium">To</label>
            <Input id="to" name="to" type="date" required defaultValue={dateTo} max={istDate()} className="h-10" />
          </div>
          <Button type="submit" variant="outline">Apply</Button>
        </form>
      </div>

      {analytics.isError && <FormError message={errorMessage(analytics.error)} />}
      {!a && !analytics.isError && <LoadingRegion label="Loading analytics"><Skeleton className="h-96" /></LoadingRegion>}
      {a && (
        <div className={cn("grid grid-cols-1 gap-6 transition-opacity", analytics.isPlaceholderData && "opacity-60")} aria-busy={analytics.isFetching}>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile label="Revenue" icon={IndianRupee} value={formatINR(a.totals.revenue)} />
            <StatTile label="Orders" icon={ShoppingBag} value={String(a.totals.orders)} />
            <StatTile label="Average order" icon={Receipt} value={formatINR(aov.toFixed(2))} />
            <StatTile label="Cart abandonment" icon={ShoppingCart} value={cart?.abandonment_rate == null ? "—" : `${cart.abandonment_rate}%`} />
          </div>

          <ChartCard title="Sales by day" description={`${shortDay(a.date_from)} – ${shortDay(a.date_to)}`}>
            <RevenueChart data={a.sales_by_day} />
          </ChartCard>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ChartCard title="Sales by category" description="Top-level categories; sub-categories roll up">
              <RankedBars data={a.sales_by_category.map((c) => ({ label: c.category, value: Number(c.revenue), detail: `${c.units} units` }))} />
            </ChartCard>
            <ChartCard title="Sales by payment method">
              <RankedBars
                data={a.sales_by_payment_method.filter((m) => m.orders > 0).map((m) => ({ label: METHOD_LABELS[m.method] ?? m.method, value: Number(m.revenue), detail: `${m.orders} orders` }))}
                emptyText="No payments in this period."
              />
            </ChartCard>
          </div>

          <ChartCard title="Top products" description="By units sold">
            {a.top_products.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">No sales in this period.</p> : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr><th className="py-2">#</th><th className="py-2">Product</th><th className="py-2 text-right">Units</th><th className="py-2 text-right">Revenue</th></tr>
                </thead>
                <tbody>
                  {a.top_products.map((p, i) => (
                    <tr key={p.product_id} className="border-t border-border">
                      <td className="py-2 text-muted-foreground tabular-nums">{i + 1}</td>
                      <td className="py-2 font-medium">{p.name}</td>
                      <td className="py-2 text-right tabular-nums">{p.units}</td>
                      <td className="py-2 text-right font-semibold tabular-nums">{formatINR(p.revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </ChartCard>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ChartCard title="Customer cohorts" description="Customers by the month they joined, and the share who have ordered (all time)">
              <table className="w-full text-left text-sm">
                <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr><th className="py-2 pr-2">Joined</th><th className="px-2 py-2 text-right">Customers</th><th className="px-2 py-2 text-right">Ordered</th><th className="w-2/5 py-2 pl-4">Share who ordered</th></tr>
                </thead>
                <tbody>
                  {a.customer_cohorts.map((c) => (
                    <tr key={c.month} className="border-t border-border">
                      <td className="py-2">{c.month}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{c.customers}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{c.ordered}</td>
                      <td className="py-2 pl-4">
                        <div className="flex items-center gap-2">
                          <div className="h-2 flex-1 overflow-hidden rounded-full bg-brand-50">
                            <div className="h-full rounded-full bg-brand" style={{ width: `${c.share_ordered}%` }} />
                          </div>
                          <span className="w-12 text-right text-xs font-semibold tabular-nums">{c.share_ordered}%</span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ChartCard>

            <ChartCard title="Carts" description="Carts started in this period, by what became of them">
              {cart && (
                <dl className="grid grid-cols-2 gap-3 text-sm">
                  {[
                    ["Became an order", cart.converted, "text-success"],
                    ["Abandoned", cart.abandoned, "text-danger"],
                    ["Still open", cart.active, "text-ink"],
                    ["Merged at sign-in", cart.merged, "text-muted-foreground"],
                    ["Recovered (abandoned, then ordered)", cart.recovered, "text-brand-800"],
                  ].map(([label, value, tone]) => (
                    <div key={label as string} className="rounded-xl bg-slate-50 p-3">
                      <dt className="text-xs text-muted-foreground">{label}</dt>
                      <dd className={cn("text-2xl font-bold tabular-nums", tone as string)}>{value}</dd>
                    </div>
                  ))}
                </dl>
              )}
              <p className="mt-3 text-xs text-muted-foreground">Abandonment rate = abandoned ÷ (abandoned + became an order). A cart is marked abandoned after 30 minutes without a change; if its owner comes back and orders, it counts as recovered.</p>
            </ChartCard>
          </div>

          <SearchSection search={a.search} />

          <ChartCard title="Coupons used" description="Orders in this period that kept their coupon">
            {a.coupons.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">No coupons used in this period.</p> : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr><th className="py-2">Code</th><th className="py-2 text-right">Orders</th><th className="py-2 text-right">Discount given</th><th className="py-2 text-right">Order revenue</th></tr>
                </thead>
                <tbody>
                  {a.coupons.map((c) => (
                    <tr key={c.code} className="border-t border-border">
                      <td className="py-2 font-mono font-semibold">{c.code}</td>
                      <td className="py-2 text-right tabular-nums">{c.orders}</td>
                      <td className="py-2 text-right tabular-nums">{formatINR(c.discount_given)}</td>
                      <td className="py-2 text-right font-semibold tabular-nums">{formatINR(c.revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </ChartCard>
        </div>
      )}
    </section>
  );
}

const percent = (value: number | null) => (value == null ? "—" : `${value}%`);

function SearchSection({ search }: { search: SearchAnalytics }) {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Searches" icon={SearchIcon} value={search.searches.toLocaleString("en-IN")} />
        <StatTile label="No results" icon={SearchX} value={percent(search.zero_result_rate)} />
        <StatTile label="Click-through" icon={MousePointerClick} value={percent(search.click_through_rate)} />
        <StatTile label="Search to purchase" icon={Target} value={percent(search.search_to_purchase_rate)} />
      </div>
      <p className="-mt-3 text-xs text-muted-foreground">
        Click-through = searches with a result opened ÷ searches that found something. Search to purchase = searches whose opened
        product the same signed-in shopper ordered within 24 hours ÷ all searches. Queries are grouped ignoring case and spaces.
      </p>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Top searches" description="Most frequent queries in this period">
          {search.top_queries.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">No searches in this period.</p> : (
            <div className="relative overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr><th className="py-2">Query</th><th className="py-2 text-right">Searches</th><th className="py-2 text-right">Avg results</th><th className="py-2 text-right">Click-through</th></tr>
                </thead>
                <tbody>
                  {search.top_queries.map((q) => (
                    <tr key={q.query} className="border-t border-border">
                      <td className="py-2 font-medium">{q.query}</td>
                      <td className="py-2 text-right tabular-nums">{q.searches}</td>
                      <td className="py-2 text-right tabular-nums">{q.avg_results}</td>
                      <td className="py-2 text-right tabular-nums">{percent(q.click_through_rate)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ChartCard>
        <ChartCard title="Searches with no results" description="What shoppers want that the catalog does not have">
          {search.zero_result_queries.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">Every search found something.</p> : (
            <div className="relative overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr><th className="py-2">Query</th><th className="py-2 text-right">Searches</th><th className="py-2 text-right">Last searched</th></tr>
                </thead>
                <tbody>
                  {search.zero_result_queries.map((q) => (
                    <tr key={q.query} className="border-t border-border">
                      <td className="py-2 font-medium">{q.query}</td>
                      <td className="py-2 text-right tabular-nums">{q.searches}</td>
                      <td className="py-2 text-right text-muted-foreground">{formatIST(q.last_searched)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ChartCard>
      </div>
    </>
  );
}
