import { cn } from "@/lib/utils";
import type { OrderStatus, PaymentStatus } from "@/types/order";

const TONE: Record<string, string> = {
  pending: "bg-amber-50 text-amber-800 ring-amber-200",
  confirmed: "bg-sky-50 text-sky-800 ring-sky-200",
  processing: "bg-brand-50 text-brand-800 ring-brand-200",
  shipped: "bg-violet-50 text-violet-800 ring-violet-200",
  delivered: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  paid: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  cancelled: "bg-slate-100 text-slate-700 ring-slate-200",
  failed: "bg-red-50 text-red-800 ring-red-200",
  refund_requested: "bg-orange-50 text-orange-800 ring-orange-200",
  returned: "bg-orange-50 text-orange-800 ring-orange-200",
  refunded: "bg-slate-100 text-slate-700 ring-slate-200",
};

export const statusLabel = (status: string) => {
  const text = status.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export function StatusBadge({ status }: { status: OrderStatus | PaymentStatus }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset", TONE[status] ?? "bg-muted ring-border")}>
      <span aria-hidden className="size-1.5 rounded-full bg-current opacity-70" />
      {statusLabel(status)}
    </span>
  );
}
