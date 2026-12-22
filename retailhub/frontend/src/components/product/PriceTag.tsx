import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Props {
  price: string;
  regularPrice: string;
  discountPercent?: number;
  size?: "sm" | "lg";
}

export function PriceTag({ price, regularPrice, discountPercent = 0, size = "sm" }: Props) {
  const reduced = Number(price) < Number(regularPrice);
  const lg = size === "lg";
  return (
    <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
      <span className={cn("font-bold tracking-tight text-ink", lg ? "text-3xl sm:text-4xl" : "text-lg")}>
        <span className="sr-only">{reduced ? "Sale price " : "Price "}</span>
        {formatINR(price)}
      </span>
      {reduced && (
        <>
          <s className={cn("text-muted-foreground", lg ? "text-base" : "text-xs")}>
            <span className="sr-only">Was </span>
            {formatINR(regularPrice)}
          </s>
          {discountPercent > 0 && (
            <span className={cn("font-semibold text-sale", lg ? "rounded-full bg-sale-soft px-2.5 py-0.5 text-sm" : "text-xs")}>
              {discountPercent}% off
            </span>
          )}
        </>
      )}
    </p>
  );
}
