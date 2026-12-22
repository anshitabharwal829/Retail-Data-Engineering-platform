import { cn } from "@/lib/utils";
import type { OrderStatus, PaymentStatus } from "@/types/order";

const TONE: Record<string, string> = {
  pending: "bg-amber-100 text-amber-900",
  confirmed: "bg-blue-100 text-blue-900",
  processing: "bg-indigo-100 text-indigo-900",
  shipped: "bg-violet-100 text-violet-900",
  delivered: "bg-green-100 text-green-900",
  paid: "bg-green-100 text-green-900",
  cancelled: "bg-neutral-200 text-neutral-800",
  failed: "bg-red-100 text-red-900",
  refund_requested: "bg-orange-100 text-orange-900",
  returned: "bg-orange-100 text-orange-900",
  refunded: "bg-neutral-200 text-neutral-800",
};

export const statusLabel = (status: string) => {
  const text = status.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export function StatusBadge({ status }: { status: OrderStatus | PaymentStatus }) {
  return (
    <span className={cn("inline-block rounded-full px-2.5 py-0.5 text-xs font-medium", TONE[status] ?? "bg-muted")}>
      {statusLabel(status)}
    </span>
  );
}
