import { Link, useParams, useSearchParams } from "react-router";

import { useOrder } from "@/api/orders";
import { AddressText } from "@/components/order/AddressForm";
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

const words = (value: string) => value.replace(/_/g, " ");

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
          <p className="mb-4 text-sm">
            Status <strong className="capitalize">{words(o.status)}</strong> · Payment{" "}
            <strong className="capitalize">{words(o.payment_status)}</strong> ({METHOD_LABEL[o.payment_method]})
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

function Line({ label, value }: { label: string; value: string }) {
  return <div className="flex justify-between"><span>{label}</span><span>{value}</span></div>;
}
