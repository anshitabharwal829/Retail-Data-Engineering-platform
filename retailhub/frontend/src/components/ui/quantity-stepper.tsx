import { Minus, Plus } from "lucide-react";

import { cn } from "@/lib/utils";

interface Props {
  value: number;
  min?: number;
  max: number;
  onChange: (value: number) => void;
  disabled?: boolean;
  size?: "sm" | "default";
  label?: string;
}

export function QuantityStepper({ value, min = 1, max, onChange, disabled, size = "default", label = "Quantity" }: Props) {
  const box = size === "sm" ? "h-9" : "h-11";
  const btn = cn(
    "grid place-items-center text-slate-600 transition-colors hover:bg-brand-50 hover:text-brand-700 disabled:cursor-not-allowed disabled:opacity-40",
    size === "sm" ? "w-9" : "w-11",
  );
  return (
    <div role="group" aria-label={label} className={cn("inline-flex items-center overflow-hidden rounded-xl border border-border bg-white shadow-sm", box)}>
      <button type="button" className={btn} onClick={() => onChange(value - 1)} disabled={disabled || value <= min} aria-label="Decrease quantity">
        <Minus className="size-4" />
      </button>
      <output aria-live="polite" className="min-w-8 text-center text-sm font-semibold tabular-nums">{value}</output>
      <button type="button" className={btn} onClick={() => onChange(value + 1)} disabled={disabled || value >= max} aria-label="Increase quantity">
        <Plus className="size-4" />
      </button>
    </div>
  );
}
