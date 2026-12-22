import { Check, X } from "lucide-react";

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
              <span aria-hidden className={cn("absolute left-[11px] top-6 h-full w-0.5", done ? "bg-brand" : "bg-border")} />
            )}
            <span
              aria-hidden
              className={cn(
                "relative z-10 grid size-6 shrink-0 place-items-center rounded-full border-2 text-white",
                step === "cancelled" ? "border-danger bg-danger" : done ? "border-brand bg-brand" : "border-border bg-white",
                done && i === current && step !== "cancelled" && "ring-4 ring-brand-100",
              )}
            >
              {step === "cancelled" ? <X className="size-3.5" /> : done && <Check className="size-3.5" />}
            </span>
            <div className="text-sm">
              <p className={cn("font-semibold text-ink", !done && "font-medium text-slate-400")}>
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
