import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { type BulkResult, useAdminOrders, useBulkStatus } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { StatusBadge, statusLabel } from "@/components/order/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatINR, formatIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { OrderStatus } from "@/types/order";

const PAGE = 25;
const STATUSES: OrderStatus[] = ["pending", "confirmed", "processing", "shipped", "delivered", "refund_requested", "returned", "refunded", "cancelled"];
const BULK_TARGETS: OrderStatus[] = ["processing", "shipped", "delivered", "cancelled"];
const METHODS = [
  ["", "Any payment"], ["cod", "Cash on delivery"], ["upi", "UPI"], ["card_mock", "Card"], ["wallet_mock", "Wallet"],
] as const;

export default function AdminOrders() {
  const [params, setParams] = useSearchParams();
  const orders = useAdminOrders(params);
  const bulk = useBulkStatus();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [results, setResults] = useState<BulkResult[] | null>(null);
  const status = params.get("status") ?? "";
  const offset = Number(params.get("offset") ?? 0) || 0;

  function set(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("offset" in changes)) next.delete("offset");
    setParams(next);
    setSelected(new Set());
  }

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    set({
      q: String(f.get("q") ?? "").trim(),
      payment_method: String(f.get("payment_method") ?? ""),
      date_from: String(f.get("date_from") ?? ""),
      date_to: String(f.get("date_to") ?? ""),
    });
  }

  function runBulk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const target = String(new FormData(event.currentTarget).get("target")) as OrderStatus;
    bulk.mutate(
      { order_numbers: [...selected], status: target },
      { onSuccess: (r) => { setResults(r); setSelected(new Set()); } },
    );
  }

  const data = orders.data;
  const rows = data?.items ?? [];
  const allChosen = rows.length > 0 && rows.every((r) => selected.has(r.order_number));
  const countAll = Object.values(data?.status_counts ?? {}).reduce((a, b) => a + (b ?? 0), 0);

  return (
    <section>
      <h1 className="mb-6 text-3xl font-bold">Orders</h1>

      <div role="tablist" aria-label="Order status" className="mb-5 flex flex-wrap gap-1 rounded-2xl bg-white p-1.5 shadow-card ring-1 ring-border/70">
        {[{ value: "", label: "All", count: countAll }, ...STATUSES.map((s) => ({ value: s, label: statusLabel(s), count: data?.status_counts[s] ?? 0 }))].map((tab) => (
          <button
            key={tab.value}
            role="tab"
            aria-selected={status === tab.value}
            onClick={() => set({ status: tab.value })}
            className={cn("rounded-xl px-3.5 py-2 text-sm font-medium transition-colors", status === tab.value ? "bg-brand text-white shadow-sm" : "text-slate-600 hover:bg-brand-50 hover:text-brand-800")}
          >
            {tab.label} <span className="text-xs opacity-75">({tab.count})</span>
          </button>
        ))}
      </div>

      <form onSubmit={applyFilters} className="mb-5 flex flex-wrap items-end gap-3 rounded-2xl border border-border/70 bg-white p-4 shadow-card" key={params.toString()}>
        <div className="grid gap-1">
          <label htmlFor="q" className="text-xs font-medium">Order number or email</label>
          <Input id="q" name="q" defaultValue={params.get("q") ?? ""} className="h-10 w-56" />
        </div>
        <div className="grid gap-1">
          <label htmlFor="payment_method" className="text-xs font-medium">Payment</label>
          <select id="payment_method" name="payment_method" defaultValue={params.get("payment_method") ?? ""} className="h-10 rounded-xl border border-border bg-white px-3 text-sm shadow-sm focus-visible:border-brand-500 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100">
            {METHODS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        <div className="grid gap-1">
          <label htmlFor="date_from" className="text-xs font-medium">From (IST)</label>
          <Input id="date_from" name="date_from" type="date" defaultValue={params.get("date_from") ?? ""} className="h-10" />
        </div>
        <div className="grid gap-1">
          <label htmlFor="date_to" className="text-xs font-medium">To (IST)</label>
          <Input id="date_to" name="date_to" type="date" defaultValue={params.get("date_to") ?? ""} className="h-10" />
        </div>
        <Button type="submit" variant="outline">Filter</Button>
      </form>

      {selected.size > 0 && (
        <form onSubmit={runBulk} className="mb-3 flex flex-wrap items-center gap-3 rounded-2xl border border-brand-200 bg-brand-50 p-3 text-sm">
          <span>{selected.size} selected</span>
          <label className="flex items-center gap-2">
            Move to
            <select name="target" className="h-9 rounded-xl border border-border bg-white px-3 shadow-sm">
              {BULK_TARGETS.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
            </select>
          </label>
          <Button type="submit" size="sm" disabled={bulk.isPending}>Apply</Button>
        </form>
      )}
      {bulk.isError && <FormError message={errorMessage(bulk.error)} />}
      {results && (
        <div role="status" className="mb-3 rounded-2xl border border-border bg-white p-4 text-sm shadow-card">
          <p>{results.filter((r) => r.ok).length} updated, {results.filter((r) => !r.ok).length} not changed.</p>
          <ul className="mt-1 list-disc pl-5 text-danger">
            {results.filter((r) => !r.ok).map((r) => <li key={r.order_number}>{r.order_number}: {r.error}</li>)}
          </ul>
        </div>
      )}

      {orders.isError && <FormError message={errorMessage(orders.error)} />}
      <div className="relative overflow-x-auto rounded-2xl border border-border/70 bg-white shadow-card">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <tr>
              <th className="p-3">
                <input
                  type="checkbox"
                  aria-label="Select all orders on this page"
                  checked={allChosen}
                  onChange={() => setSelected(allChosen ? new Set() : new Set(rows.map((r) => r.order_number)))}
                  className="h-4 w-4 accent-brand"
                />
              </th>
              <th className="p-3">Order</th>
              <th className="p-3">Placed</th>
              <th className="p-3">Customer</th>
              <th className="p-3">Status</th>
              <th className="p-3">Payment</th>
              <th className="p-3 text-right">Total</th>
            </tr>
          </thead>
          <tbody aria-busy={orders.isFetching}>
            {rows.map((r) => (
              <tr key={r.order_number} className="border-t border-border transition-colors hover:bg-brand-50/40">
                <td className="p-3">
                  <input
                    type="checkbox"
                    aria-label={`Select ${r.order_number}`}
                    checked={selected.has(r.order_number)}
                    onChange={() => {
                      const next = new Set(selected);
                      if (next.has(r.order_number)) next.delete(r.order_number);
                      else next.add(r.order_number);
                      setSelected(next);
                    }}
                    className="h-4 w-4 accent-brand"
                  />
                </td>
                <td className="p-3 font-medium"><Link to={`/admin/orders/${r.order_number}`} className="font-semibold text-brand hover:text-brand-800">{r.order_number}</Link></td>
                <td className="p-3 whitespace-nowrap">{formatIST(r.created_at)}</td>
                <td className="p-3">{r.customer_name}<br /><span className="text-xs text-muted-foreground">{r.customer_email}</span></td>
                <td className="p-3"><StatusBadge status={r.status} /></td>
                <td className="p-3"><StatusBadge status={r.payment_status} /></td>
                <td className="p-3 text-right font-semibold tabular-nums">{formatINR(r.total_amount)}</td>
              </tr>
            ))}
            {data && rows.length === 0 && (
              <tr><td colSpan={7} className="p-8 text-center text-muted-foreground">No orders match these filters.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {data && data.total > PAGE && (
        <nav aria-label="Pages" className="mt-4 flex items-center justify-end gap-3 text-sm">
          <span>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => set({ offset: String(Math.max(0, offset - PAGE)) })}>Previous</Button>
          <Button variant="outline" size="sm" disabled={offset + PAGE >= data.total} onClick={() => set({ offset: String(offset + PAGE) })}>Next</Button>
        </nav>
      )}
    </section>
  );
}
