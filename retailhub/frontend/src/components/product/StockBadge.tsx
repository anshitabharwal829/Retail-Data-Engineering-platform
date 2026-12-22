import { cn } from "@/lib/utils";
import type { StockStatus } from "@/types/catalog";

export function StockBadge({ status, left }: { status: StockStatus; left?: number | null }) {
  const text =
    status === "out_of_stock" ? "Out of stock" : status === "low_stock" ? `Only ${left} left` : "In stock";
  return (
    <p
      className={cn(
        "inline-flex items-center gap-2 text-sm font-semibold",
        status === "out_of_stock" && "text-danger",
        status === "low_stock" && "text-warning",
        status === "in_stock" && "text-success",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "size-2 rounded-full",
          status === "out_of_stock" && "bg-danger",
          status === "low_stock" && "animate-pulse bg-amber-500",
          status === "in_stock" && "bg-emerald-500",
        )}
      />
      {text}
    </p>
  );
}
