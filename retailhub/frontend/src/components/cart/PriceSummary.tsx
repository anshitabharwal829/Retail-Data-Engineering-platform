import { formatINR } from "@/lib/format";
import type { Totals } from "@/types/cart";

export function PriceSummary({ totals, couponCode }: { totals: Totals; couponCode?: string | null }) {
  const remaining = Number(totals.free_shipping_remaining);
  return (
    <div className="grid gap-2 text-sm">
      <Row label="Subtotal" value={formatINR(totals.subtotal)} />
      {Number(totals.discount) > 0 && (
        <Row label={`Discount${couponCode ? ` (${couponCode})` : ""}`} value={`−${formatINR(totals.discount)}`} className="text-green-700" />
      )}
      <Row label="Shipping" value={Number(totals.shipping) === 0 ? "Free" : formatINR(totals.shipping)} />
      <div className="mt-1 border-t border-border pt-3">
        <Row label="Total" value={formatINR(totals.total)} className="text-base font-semibold" />
        <p className="mt-1 text-xs text-muted-foreground">Includes {formatINR(totals.tax)} GST</p>
      </div>
      {remaining > 0 && Number(totals.subtotal) > 0 && (
        <p className="rounded-md bg-muted p-2 text-xs">Add {formatINR(remaining)} more for free shipping.</p>
      )}
    </div>
  );
}

function Row({ label, value, className }: { label: string; value: string; className?: string }) {
  return (
    <div className={`flex justify-between gap-4 ${className ?? ""}`}>
      <span>{label}</span>
      <span>{value}</span>
    </div>
  );
}
