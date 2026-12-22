import { ArrowLeft } from "lucide-react";
import { type FormEvent } from "react";
import { Link, useParams } from "react-router";

import { useAdminOrder, useUpdateOrderStatus } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { AddressText } from "@/components/order/AddressForm";
import { StatusBadge, statusLabel } from "@/components/order/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { formatINR, formatIST } from "@/lib/format";
import type { OrderStatus } from "@/types/order";
import NotFound from "../NotFound";

export default function AdminOrderDetail() {
  const { orderNumber = "" } = useParams();
  const order = useAdminOrder(orderNumber);
  const update = useUpdateOrderStatus();

  if (order.isPending)
    return (
      <LoadingRegion label="Loading order">
        <Skeleton className="mb-6 h-9 w-72" />
        <Skeleton className="h-80 rounded-2xl" />
      </LoadingRegion>
    );
  if (order.isError) return <NotFound />;
  const o = order.data;
  const rejecting = (value: string) => o.status === "refund_requested" && value === "delivered";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    update.mutate(
      { orderNumber: o.order_number, status: String(f.get("status")) as OrderStatus, notes: String(f.get("notes") ?? "").trim() },
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6">
      <Link to="/admin/orders" className="inline-flex items-center gap-1 text-sm font-semibold text-brand hover:text-brand-800"><ArrowLeft className="size-4" aria-hidden /> All orders</Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-3xl font-bold">{o.order_number}</h1>
        <StatusBadge status={o.status} />
        <StatusBadge status={o.payment_status} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="grid content-start gap-6">
          <Card>
            <h2 className="mb-3 font-bold">Items</h2>
            <table className="w-full text-sm">
              <thead className="text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr><th className="pb-2">Product</th><th className="pb-2">Qty</th><th className="pb-2 text-right">Unit</th><th className="pb-2 text-right">Line total</th></tr>
              </thead>
              <tbody>
                {o.items.map((i) => (
                  <tr key={i.variant_id} className="border-t border-border">
                    <td className="py-2">{i.product_name}{i.variant_name !== "Standard" && <span className="text-muted-foreground"> · {i.variant_name}</span>}</td>
                    <td className="py-2">{i.quantity}</td>
                    <td className="py-2 text-right">{formatINR(i.unit_price)}</td>
                    <td className="py-2 text-right">{formatINR(i.line_total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <dl className="mt-4 grid grid-cols-[1fr_auto] gap-1 border-t border-border pt-3 text-sm">
              <dt>Subtotal</dt><dd className="text-right">{formatINR(o.subtotal)}</dd>
              <dt>Discount {o.coupon_code && `(${o.coupon_code})`}</dt><dd className="text-right">−{formatINR(o.discount_amount)}</dd>
              <dt>Shipping</dt><dd className="text-right">{formatINR(o.shipping_amount)}</dd>
              <dt className="font-semibold">Total</dt><dd className="text-right font-semibold">{formatINR(o.total_amount)}</dd>
              <dt className="text-muted-foreground">GST included</dt><dd className="text-right text-muted-foreground">{formatINR(o.tax_amount)}</dd>
            </dl>
          </Card>

          <Card>
            <h2 className="mb-3 font-bold">History</h2>
            <ol className="grid gap-2 text-sm">
              {o.history.map((h, i) => (
                <li key={i} className="flex flex-wrap gap-x-3">
                  <span className="w-40 text-muted-foreground">{formatIST(h.created_at)}</span>
                  <span>{h.from_status ? `${statusLabel(h.from_status)} → ` : ""}<strong>{statusLabel(h.to_status)}</strong></span>
                  {h.notes && <span className="text-muted-foreground">“{h.notes}”</span>}
                </li>
              ))}
            </ol>
          </Card>
        </div>

        <div className="grid content-start gap-6">
          <Card>
            <h2 className="mb-3 font-bold">Update status</h2>
            {o.allowed_next.length === 0 ? (
              <p className="text-sm text-muted-foreground">This order is closed. No more changes are possible.</p>
            ) : (
              // key: a fresh form (choices and note) after every status change
              <form key={o.status} onSubmit={submit} className="grid gap-3">
                <fieldset className="grid gap-2">
                  <legend className="mb-1 text-sm">Move to</legend>
                  {o.allowed_next.map((s, i) => (
                    <label key={s} className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-border px-3 py-2 text-sm transition-colors hover:border-brand-200 has-[:checked]:border-brand has-[:checked]:bg-brand-50">
                      <input type="radio" name="status" value={s} defaultChecked={i === 0} className="accent-brand" />
                      {rejecting(s) ? "Delivered (reject the return)" : statusLabel(s)}
                    </label>
                  ))}
                </fieldset>
                <div className="grid gap-1">
                  <label htmlFor="notes" className="text-sm">Note (shown in the history; needed to reject a return)</label>
                  <Input id="notes" name="notes" maxLength={500} />
                </div>
                <FormError message={update.isError ? errorMessage(update.error) : null} />
                <Button type="submit" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save"}</Button>
              </form>
            )}
          </Card>
          <Card className="text-sm">
            <h2 className="mb-2 font-bold">Customer</h2>
            <p>{o.customer.name}</p>
            <p className="text-muted-foreground">{o.customer.email}</p>
            <h3 className="mb-1 mt-4 font-semibold">Ship to</h3>
            <AddressText address={o.shipping_address} />
            <p className="mt-4 text-muted-foreground">Placed {formatIST(o.created_at)} · {o.payment_method.replace("_mock", "")}</p>
          </Card>
        </div>
      </div>
    </div>
  );
}
