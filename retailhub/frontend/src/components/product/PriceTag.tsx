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
  return (
    <p className="flex flex-wrap items-baseline gap-x-2">
      <span className={cn("font-semibold", size === "lg" ? "text-3xl" : "text-base")}>
        <span className="sr-only">{reduced ? "Sale price " : "Price "}</span>
        {formatINR(price)}
      </span>
      {reduced && (
        <>
          <s className="text-sm text-muted-foreground">
            <span className="sr-only">Was </span>
            {formatINR(regularPrice)}
          </s>
          {discountPercent > 0 && (
            <span className="text-sm font-medium text-green-700">{discountPercent}% off</span>
          )}
        </>
      )}
    </p>
  );
}
