import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import type { ProductSummary } from "@/types/catalog";

import { ProductCard } from "./ProductCard";

const GRID = "grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-5 lg:grid-cols-4";

interface ProductGridProps {
  products: ProductSummary[];
  className?: string;
  /** Called when a card is opened (search pages report the click). */
  onOpen?: (product: ProductSummary) => void;
}

export function ProductGrid({ products, className, onOpen }: ProductGridProps) {
  return (
    <ul className={cn(GRID, className)}>
      {products.map((product) => (
        <li key={product.id} className="rounded-2xl has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-500 has-[:focus-visible]:ring-offset-2">
          <ProductCard product={product} onOpen={onOpen} />
        </li>
      ))}
    </ul>
  );
}

export function ProductGridSkeleton({ count = 8, className }: { count?: number; className?: string }) {
  return (
    <ul className={cn(GRID, className)} aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <li key={i} className="overflow-hidden rounded-2xl border border-border/70 bg-white">
          <Skeleton className="aspect-square rounded-none" />
          <div className="space-y-2 p-4">
            <Skeleton className="h-3 w-1/3" />
            <Skeleton className="h-4 w-4/5" />
            <Skeleton className="mt-4 h-5 w-1/3" />
          </div>
        </li>
      ))}
    </ul>
  );
}
