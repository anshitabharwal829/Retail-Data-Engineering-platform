import { formatIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Order, OrderStatus } from "@/types/order";

import { statusLabel } from "./StatusBadge";

const STEPS: OrderStatus[] = ["confirmed", "processing", "shipped", "delivered"];
const AFTER_DELIVERY: OrderStatus[] = ["refund_requested", "returned", "refunded"];

/** The delivery steps, with when each one happened; or the ending if the order left that path. */
export function OrderTimeline({ order }: { order: Order }) {
  const reached = new Map<OrderStatus, string>();
  for (const change of order.history) reached.set(change.to_status, change.created_at);
  const cancelled = order.status === "cancelled";
  const steps = cancelled
    ? [...STEPS.filter((s) => reached.has(s)), "cancelled" as OrderStatus]
    : [...STEPS, ...AFTER_DELIVERY.filter((s) => reached.has(s))];
  const current = steps.indexOf(order.status);

  return (
    <ol className="grid gap-0" aria-label="Order progress">
      {steps.map((step, i) => {
        const at = reached.get(step);
        const done = at !== undefined && (current === -1 || i <= current);
        return (
          <li key={step} className="relative flex gap-3 pb-5 last:pb-0">
            {i < steps.length - 1 && (
              <span aria-hidden className={cn("absolute left-[9px] top-5 h-full w-0.5", done ? "bg-brand" : "bg-border")} />
            )}
            <span
              aria-hidden
              className={cn(
                "relative z-10 mt-0.5 h-5 w-5 shrink-0 rounded-full border-2",
                step === "cancelled" ? "border-danger bg-danger" : done ? "border-brand bg-brand" : "border-border bg-white",
              )}
            />
            <div className="text-sm">
              <p className={cn("font-medium", !done && "text-muted-foreground")}>
                {statusLabel(step)}
                <span className="sr-only">{done ? " (done)" : " (not yet)"}</span>
              </p>
              {done && at && <p className="text-xs text-muted-foreground">{formatIST(at)}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
