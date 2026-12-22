import { Pencil, Plus } from "lucide-react";
import { type FormEvent, useState } from "react";

import { useCoupons, useSaveCoupon } from "@/api/admin";
import { useCategories } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { formatDateIST, formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Coupon, CouponFields, CouponStatus } from "@/types/admin";

import { fromISTInput, toISTInput } from "./ProductEditor";
import { flatCategories } from "./Products";

const STATUS: Record<CouponStatus, { label: string; className: string }> = {
  active: { label: "Active", className: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  scheduled: { label: "Scheduled", className: "bg-sky-50 text-sky-800 ring-sky-200" },
  expired: { label: "Expired", className: "bg-slate-100 text-slate-700 ring-slate-200" },
  used_up: { label: "Used up", className: "bg-amber-50 text-amber-800 ring-amber-200" },
  inactive: { label: "Switched off", className: "bg-slate-100 text-slate-700 ring-slate-200" },
};

const describe = (c: Coupon) =>
  c.discount_type === "percentage"
    ? `${Number(c.discount_value)}% off${c.max_discount_amount ? `, up to ${formatINR(c.max_discount_amount)}` : ""}`
    : `${formatINR(c.discount_value)} off`;

function CouponForm({ coupon, onDone }: { coupon: Coupon | null; onDone: () => void }) {
  const save = useSaveCoupon();
  const categories = useCategories();
  const [type, setType] = useState(coupon?.discount_type ?? "percentage");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const t = (name: string) => String(f.get(name) ?? "").trim();
    const num = (name: string) => (t(name) ? Number(t(name)) : null);
    const cats = f.getAll("categories").map(Number);
    const fields: CouponFields = {
      description: t("description") || null,
      discount_type: type,
      discount_value: t("discount_value"),
      min_order_amount: t("min_order_amount") || null,
      max_discount_amount: type === "percentage" ? t("max_discount_amount") || null : null,
      usage_limit: num("usage_limit"),
      per_user_limit: num("per_user_limit"),
      valid_from: fromISTInput(t("valid_from")),
      valid_until: fromISTInput(t("valid_until")),
      is_active: f.get("is_active") === "on",
      applicable_categories: cats.length ? cats : null,
      applicable_products: coupon?.applicable_products ?? null,
    };
    save.mutate({ id: coupon?.id ?? null, code: t("code"), fields }, { onSuccess: onDone });
  }

  const label = "text-xs font-medium";
  return (
    <form onSubmit={submit} className="mb-6 grid gap-4 rounded-2xl border border-brand-200 bg-white p-5 shadow-card sm:grid-cols-4">
      <h2 className="font-semibold sm:col-span-4">{coupon ? `Edit ${coupon.code}` : "New coupon"}</h2>
      <div className="grid gap-1">
        <label htmlFor="code" className={label}>Code</label>
        {coupon ? <p className="flex h-10 items-center font-mono font-semibold">{coupon.code}</p> : (
          <Input id="code" name="code" required minLength={3} maxLength={40} pattern="[A-Za-z0-9_\-]+" className="h-10 font-mono uppercase" />
        )}
      </div>
      <div className="grid gap-1 sm:col-span-3">
        <label htmlFor="description" className={label}>Description (shown to shoppers)</label>
        <Input id="description" name="description" maxLength={255} defaultValue={coupon?.description ?? ""} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="discount_type" className={label}>Type</label>
        <Select id="discount_type" value={type} onChange={(e) => setType(e.target.value as typeof type)} className="h-10">
          <option value="percentage">Percent off</option>
          <option value="fixed">Amount off (₹)</option>
        </Select>
      </div>
      <div className="grid gap-1">
        <label htmlFor="discount_value" className={label}>{type === "percentage" ? "Percent" : "Amount (₹)"}</label>
        <Input id="discount_value" name="discount_value" required inputMode="decimal" pattern="\d+(\.\d{1,2})?" defaultValue={coupon?.discount_value} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="max_discount_amount" className={label}>Biggest discount (₹)</label>
        <Input id="max_discount_amount" name="max_discount_amount" inputMode="decimal" disabled={type !== "percentage"} placeholder={type === "percentage" ? "No cap" : "—"} defaultValue={coupon?.max_discount_amount ?? ""} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="min_order_amount" className={label}>Minimum order (₹)</label>
        <Input id="min_order_amount" name="min_order_amount" inputMode="decimal" placeholder="None" defaultValue={coupon?.min_order_amount ?? ""} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="usage_limit" className={label}>Total uses</label>
        <Input id="usage_limit" name="usage_limit" type="number" min={1} placeholder="Unlimited" defaultValue={coupon?.usage_limit ?? ""} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="per_user_limit" className={label}>Uses per customer</label>
        <Input id="per_user_limit" name="per_user_limit" type="number" min={1} placeholder="Unlimited" defaultValue={coupon?.per_user_limit ?? ""} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="valid_from" className={label}>Starts (IST)</label>
        <Input id="valid_from" name="valid_from" type="datetime-local" defaultValue={toISTInput(coupon?.valid_from ?? null)} className="h-10" />
      </div>
      <div className="grid gap-1">
        <label htmlFor="valid_until" className={label}>Ends (IST)</label>
        <Input id="valid_until" name="valid_until" type="datetime-local" defaultValue={toISTInput(coupon?.valid_until ?? null)} className="h-10" />
      </div>
      <fieldset className="sm:col-span-4">
        <legend className={label}>Only for these categories (none ticked = the whole shop)</legend>
        <div className="mt-2 flex max-h-32 flex-wrap gap-x-4 gap-y-1 overflow-auto text-sm">
          {flatCategories(categories.data).filter((c) => !c.label.startsWith("—")).map((c) => (
            <label key={c.id} className="flex items-center gap-1.5">
              <input type="checkbox" name="categories" value={c.id} defaultChecked={coupon?.applicable_categories?.includes(c.id)} className="size-4 accent-brand" /> {c.label}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="flex items-center gap-2 text-sm sm:col-span-4">
        <input type="checkbox" name="is_active" defaultChecked={coupon?.is_active ?? true} className="size-4 accent-brand" /> Switched on
      </label>
      {save.isError && <div className="sm:col-span-4"><FormError message={errorMessage(save.error)} /></div>}
      <div className="flex gap-2 sm:col-span-4">
        <Button type="submit" disabled={save.isPending}>{coupon ? "Save coupon" : "Create coupon"}</Button>
        <Button type="button" variant="ghost" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

export default function AdminCoupons() {
  const coupons = useCoupons();
  const [editing, setEditing] = useState<Coupon | "new" | null>(null);

  return (
    <section>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Coupons</h1>
          <p className="text-sm text-muted-foreground">Coupons are never deleted: switch one off to stop it. Usage counts orders that kept the coupon (not cancelled or refunded).</p>
        </div>
        {editing === null && <Button size="sm" onClick={() => setEditing("new")}><Plus className="size-4" aria-hidden /> New coupon</Button>}
      </div>

      {editing !== null && <CouponForm key={editing === "new" ? "new" : editing.id} coupon={editing === "new" ? null : editing} onDone={() => setEditing(null)} />}

      {coupons.isError && <FormError message={errorMessage(coupons.error)} />}
      <div className="relative overflow-x-auto rounded-2xl border border-border/70 bg-white shadow-card">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <tr>
              <th className="p-3">Code</th>
              <th className="p-3">Discount</th>
              <th className="p-3">Valid</th>
              <th className="p-3 text-right">Used</th>
              <th className="p-3 text-right">Orders</th>
              <th className="p-3 text-right">Discount given</th>
              <th className="p-3 text-right">Order revenue</th>
              <th className="p-3">Status</th>
              <th className="p-3"><span className="sr-only">Edit</span></th>
            </tr>
          </thead>
          <tbody>
            {coupons.data?.map((c) => (
              <tr key={c.id} className="border-t border-border">
                <td className="p-3">
                  <p className="font-mono font-semibold">{c.code}</p>
                  {c.description && <p className="max-w-56 truncate text-xs text-muted-foreground">{c.description}</p>}
                </td>
                <td className="p-3">
                  {describe(c)}
                  {c.min_order_amount && <p className="text-xs text-muted-foreground">on {formatINR(c.min_order_amount)}+</p>}
                </td>
                <td className="p-3 whitespace-nowrap text-xs">
                  {c.valid_from ? formatDateIST(c.valid_from) : "Now"} – {c.valid_until ? formatDateIST(c.valid_until) : "no end"}
                </td>
                <td className="p-3 text-right tabular-nums">{c.used_count}{c.usage_limit ? ` / ${c.usage_limit}` : ""}</td>
                <td className="p-3 text-right tabular-nums">{c.orders}</td>
                <td className="p-3 text-right tabular-nums">{formatINR(c.discount_given)}</td>
                <td className="p-3 text-right font-semibold tabular-nums">{formatINR(c.revenue)}</td>
                <td className="p-3">
                  <span className={cn("inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset", STATUS[c.status].className)}>{STATUS[c.status].label}</span>
                </td>
                <td className="p-3">
                  <Button variant="ghost" size="sm" aria-label={`Edit ${c.code}`} onClick={() => setEditing(c)}><Pencil className="size-4" aria-hidden /></Button>
                </td>
              </tr>
            ))}
            {coupons.data?.length === 0 && <tr><td colSpan={9} className="p-8 text-center text-muted-foreground">No coupons yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
