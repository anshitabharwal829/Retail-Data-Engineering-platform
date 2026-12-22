import { Truck } from "lucide-react";

import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Totals } from "@/types/cart";

/** Same threshold as the backend's quote rules; only used to draw the progress bar. */
const FREE_SHIPPING_AT = 499;

export function PriceSummary({ totals, couponCode }: { totals: Totals; couponCode?: string | null }) {
  const remaining = Number(totals.free_shipping_remaining);
  const progress = Math.max(0, Math.min(100, ((FREE_SHIPPING_AT - remaining) / FREE_SHIPPING_AT) * 100));
  return (
    <div className="grid gap-2.5 text-sm">
      <Row label="Subtotal" value={formatINR(totals.subtotal)} />
      {Number(totals.discount) > 0 && (
        <Row label={`Discount${couponCode ? ` (${couponCode})` : ""}`} value={`−${formatINR(totals.discount)}`} className="font-medium text-success" />
      )}
      <Row
        label="Shipping"
        value={Number(totals.shipping) === 0 ? "Free" : formatINR(totals.shipping)}
        className={Number(totals.shipping) === 0 ? "[&>span:last-child]:font-semibold [&>span:last-child]:text-success" : undefined}
      />
      <div className="mt-2 border-t border-dashed border-border pt-4">
        <Row label="Total" value={formatINR(totals.total)} className="text-lg font-bold text-ink" />
        <p className="mt-1 text-xs text-muted-foreground">Includes {formatINR(totals.tax)} GST</p>
      </div>
      {remaining > 0 && Number(totals.subtotal) > 0 && (
        <div className="mt-1 rounded-xl bg-accent-soft p-3 text-xs text-slate-700">
          <p className="flex items-center gap-1.5">
            <Truck className="size-4 text-sale" aria-hidden />
            Add <strong className="text-ink">{formatINR(remaining)}</strong> more for free shipping.
          </p>
          <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-amber-200/60">
            <div className="h-full rounded-full bg-accent-hover transition-all duration-500" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}
    </div>
  );
}

function Row({ label, value, className }: { label: string; value: string; className?: string }) {
  return (
    <div className={cn("flex justify-between gap-4 text-slate-600", className)}>
      <span>{label}</span>
      <span className="tabular-nums text-ink">{value}</span>
    </div>
  );
}
