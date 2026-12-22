import { type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { useCustomers } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { formatDateIST, formatINR, timeAgo } from "@/lib/format";

const PAGE = 25;

export default function AdminCustomers() {
  const [params, setParams] = useSearchParams();
  const customers = useCustomers(params);
  const offset = Number(params.get("offset") ?? 0) || 0;

  function set(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("offset" in changes)) next.delete("offset");
    setParams(next);
  }

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    set({ q: String(f.get("q") ?? "").trim(), status: String(f.get("status") ?? ""), sort: String(f.get("sort") ?? "") });
  }

  const data = customers.data;

  return (
    <section>
      <h1 className="mb-6 text-3xl font-bold">Customers</h1>
      <form onSubmit={filter} key={params.toString()} className="mb-5 flex flex-wrap items-end gap-3 rounded-2xl border border-border/70 bg-white p-4 shadow-card">
        <div className="grid gap-1">
          <label htmlFor="q" className="text-xs font-medium">Name, email or phone</label>
          <Input id="q" name="q" type="search" defaultValue={params.get("q") ?? ""} className="h-10 w-64" />
        </div>
        <div className="grid gap-1">
          <label htmlFor="status" className="text-xs font-medium">Account</label>
          <Select id="status" name="status" defaultValue={params.get("status") ?? ""} className="h-10 w-36">
            <option value="">Any</option>
            <option value="active">Active</option>
            <option value="inactive">Deactivated</option>
          </Select>
        </div>
        <div className="grid gap-1">
          <label htmlFor="sort" className="text-xs font-medium">Sort by</label>
          <Select id="sort" name="sort" defaultValue={params.get("sort") ?? "newest"} className="h-10 w-44">
            <option value="newest">Newest first</option>
            <option value="spent">Most spent</option>
            <option value="orders">Most orders</option>
          </Select>
        </div>
        <Button type="submit" variant="outline">Search</Button>
      </form>

      {customers.isError && <FormError message={errorMessage(customers.error)} />}
      <div className="relative overflow-x-auto rounded-2xl border border-border/70 bg-white shadow-card">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <tr>
              <th className="p-3">Customer</th>
              <th className="p-3">Joined</th>
              <th className="p-3 text-right">Orders</th>
              <th className="p-3 text-right">Spent</th>
              <th className="p-3">Last order</th>
              <th className="p-3">Account</th>
            </tr>
          </thead>
          <tbody aria-busy={customers.isFetching}>
            {data?.items.map((c) => (
              <tr key={c.id} className="border-t border-border transition-colors hover:bg-brand-50/40">
                <td className="p-3">
                  <Link to={`/admin/customers/${c.id}`} className="font-semibold text-brand hover:text-brand-800">{c.first_name} {c.last_name}</Link>
                  <p className="text-xs text-muted-foreground">{c.email}</p>
                </td>
                <td className="p-3 whitespace-nowrap">{formatDateIST(c.created_at)}</td>
                <td className="p-3 text-right tabular-nums">{c.orders}</td>
                <td className="p-3 text-right font-semibold tabular-nums">{formatINR(c.total_spent)}</td>
                <td className="p-3 whitespace-nowrap">{c.last_order_at ? timeAgo(c.last_order_at) : "—"}</td>
                <td className="p-3"><Badge tone={c.is_active ? "success" : "neutral"}>{c.is_active ? "Active" : "Deactivated"}</Badge></td>
              </tr>
            ))}
            {data && data.items.length === 0 && (
              <tr><td colSpan={6} className="p-8 text-center text-muted-foreground">No customers match.</td></tr>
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
