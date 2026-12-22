import { type FormEvent, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";

import { errorMessage } from "@/api/client";
import { useCancelOrder, useOrder, useRequestReturn } from "@/api/orders";
import { FormError } from "@/components/layout/FormField";
import { AddressText } from "@/components/order/AddressForm";
import { OrderTimeline } from "@/components/order/OrderTimeline";
import { StatusBadge } from "@/components/order/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { formatINR, formatIST } from "@/lib/format";
import type { Order } from "@/types/order";
import NotFound from "./NotFound";

const METHOD_LABEL: Record<Order["payment_method"], string> = {
  cod: "Cash on delivery",
  upi: "UPI",
  card_mock: "Card",
  wallet_mock: "Wallet",
};


export default function OrderDetail() {
  const { orderNumber = "" } = useParams();
  const [params] = useSearchParams();
  const order = useOrder(orderNumber);

  if (order.isPending) return <p role="status" className="text-muted-foreground">Loading order…</p>;
  if (order.isError) return <NotFound />;
  const o = order.data;

  return (
    <div className="grid gap-6">
      {params.get("placed") && o.status !== "cancelled" && (
        <div role="status" className="rounded-lg bg-green-50 p-4 text-green-800">
          <p className="font-semibold">Thank you! Your order is placed.</p>
          <p className="text-sm">We will let you know when it ships.</p>
        </div>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-2xl font-semibold">Order {o.order_number}</h1>
        <p className="text-sm text-muted-foreground">Placed {formatIST(o.created_at)}</p>
      </div>
      <div className="grid gap-6 md:grid-cols-[1fr_320px]">
        <Card>
          <p className="mb-4 flex flex-wrap items-center gap-2 text-sm">
            <StatusBadge status={o.status} /> Payment <StatusBadge status={o.payment_status} /> ({METHOD_LABEL[o.payment_method]})
          </p>
          {o.cancel_reason && <p className="mb-4 text-sm text-danger">Cancelled: {o.cancel_reason}</p>}
          <ul className="divide-y divide-border">
            {o.items.map((item) => (
              <li key={item.variant_id} className="flex gap-4 py-3">
                <div className="h-16 w-16 shrink-0 overflow-hidden rounded bg-muted">
                  {item.image_url && <img src={item.image_url} alt="" className="h-full w-full object-cover" />}
                </div>
                <div className="flex-1 text-sm">
                  {item.product_slug ? (
                    <Link to={`/product/${item.product_slug}`} className="font-medium hover:underline">{item.product_name}</Link>
                  ) : (
                    <span className="font-medium">{item.product_name}</span>
                  )}
                  {item.variant_name !== "Standard" && <p className="text-muted-foreground">{item.variant_name}</p>}
                  <p>{item.quantity} × {formatINR(item.unit_price)}</p>
                </div>
                <p className="font-medium">{formatINR(item.line_total)}</p>
              </li>
            ))}
          </ul>
        </Card>
        <div className="grid content-start gap-6">
          <Card>
            <h2 className="mb-3 text-base font-semibold">Tracking</h2>
            <OrderTimeline order={o} />
            {(o.can_cancel || o.can_return) && <OrderActions order={o} />}
          </Card>
          <Card className="grid gap-2 text-sm">
            <h2 className="text-base font-semibold">Payment summary</h2>
            <Line label="Subtotal" value={formatINR(o.subtotal)} />
            {Number(o.discount_amount) > 0 && <Line label={`Discount${o.coupon_code ? ` (${o.coupon_code})` : ""}`} value={`−${formatINR(o.discount_amount)}`} />}
            <Line label="Shipping" value={Number(o.shipping_amount) ? formatINR(o.shipping_amount) : "Free"} />
            <div className="border-t border-border pt-2 font-semibold"><Line label="Total" value={formatINR(o.total_amount)} /></div>
            <p className="text-xs text-muted-foreground">Includes {formatINR(o.tax_amount)} GST</p>
          </Card>
          <Card>
            <h2 className="mb-2 text-base font-semibold">Delivering to</h2>
            <AddressText address={o.shipping_address} />
          </Card>
        </div>
      </div>
    </div>
  );
}

function OrderActions({ order }: { order: Order }) {
  const [open, setOpen] = useState<"cancel" | "return" | null>(null);
  const cancel = useCancelOrder();
  const requestReturn = useRequestReturn();
  const action = open === "return" ? requestReturn : cancel;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get("reason") ?? "").trim();
    action.mutate({ orderNumber: order.order_number, reason: reason || undefined }, { onSuccess: () => setOpen(null) });
  }

  if (!open) {
    return (
      <div className="mt-4 flex gap-2">
        {order.can_cancel && <Button variant="outline" size="sm" onClick={() => setOpen("cancel")}>Cancel order</Button>}
        {order.can_return && <Button variant="outline" size="sm" onClick={() => setOpen("return")}>Return items</Button>}
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="mt-4 grid gap-2 rounded-md border border-border p-3 text-sm">
      <p className="font-medium">{open === "cancel" ? "Cancel this order?" : "Ask to return this order"}</p>
      {open === "cancel" && order.payment_status === "paid" && <p className="text-muted-foreground">You will get a full refund.</p>}
      <label htmlFor="reason">{open === "cancel" ? "Reason (optional)" : "What went wrong?"}</label>
      <Input id="reason" name="reason" maxLength={255} required={open === "return"} minLength={open === "return" ? 3 : undefined} />
      <FormError message={action.isError ? errorMessage(action.error) : null} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={action.isPending}>{open === "cancel" ? "Yes, cancel it" : "Send request"}</Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(null)}>Keep order</Button>
      </div>
    </form>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between"><span>{label}</span><span>{value}</span></div>;
}
