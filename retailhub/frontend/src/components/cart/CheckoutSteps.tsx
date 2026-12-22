import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

const STEPS = ["Cart", "Address", "Payment", "Done"] as const;
export type Step = (typeof STEPS)[number];

export function CheckoutSteps({ current }: { current: Step }) {
  const at = STEPS.indexOf(current);
  return (
    <nav aria-label="Checkout steps" className="mb-8">
      <ol className="flex items-center">
        {STEPS.map((step, i) => {
          const done = i < at || current === "Done";
          return (
            <li key={step} className={cn("flex items-center", i < STEPS.length - 1 && "flex-1")} aria-current={i === at ? "step" : undefined}>
              <span className="flex items-center gap-2">
                <span
                  className={cn(
                    "grid size-8 place-items-center rounded-full text-sm font-bold transition-colors",
                    done ? "bg-brand text-white" : i === at ? "bg-brand text-white ring-4 ring-brand-100" : "border-2 border-border bg-white text-slate-400",
                  )}
                >
                  {done ? <Check className="size-4" aria-hidden /> : i + 1}
                </span>
                <span className={cn("hidden text-sm font-semibold sm:inline", i <= at ? "text-ink" : "text-slate-400")}>{step}</span>
                {done && <span className="sr-only">(done)</span>}
              </span>
              {i < STEPS.length - 1 && (
                <span aria-hidden className={cn("mx-3 h-0.5 flex-1 rounded-full", i < at ? "bg-brand" : "bg-border")} />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
