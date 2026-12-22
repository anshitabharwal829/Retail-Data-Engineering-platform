import { cn } from "@/lib/utils";
import type { StockStatus } from "@/types/catalog";

export function StockBadge({ status, left }: { status: StockStatus; left?: number | null }) {
  const text =
    status === "out_of_stock" ? "Out of stock" : status === "low_stock" ? `Only ${left} left` : "In stock";
  return (
    <p
      className={cn(
        "text-sm font-medium",
        status === "out_of_stock" && "text-danger",
        status === "low_stock" && "text-amber-700",
        status === "in_stock" && "text-green-700",
      )}
    >
      {text}
    </p>
  );
}
