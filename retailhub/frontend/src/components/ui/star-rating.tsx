import { Star } from "lucide-react";

import { cn } from "@/lib/utils";

/** Shows nothing for a product with no reviews yet: no made-up ratings. */
export function StarRating({ average, count, className }: { average?: string | number | null; count?: number | null; className?: string }) {
  if (!count || average == null) return null;
  const value = Number(average);
  return (
    <p className={cn("flex items-center gap-1 text-xs text-muted-foreground", className)}>
      <span className="flex" aria-hidden>
        <Stars value={value} />
      </span>
      <span className="font-semibold text-slate-700">{value.toFixed(1)}</span>
      <span className="sr-only">out of 5, from</span>
      <span>({count}<span className="sr-only"> {count === 1 ? "review" : "reviews"}</span>)</span>
    </p>
  );
}

/** Five stars filled to the nearest half. Decorative: callers give the number in text. */
export function Stars({ value, className = "size-3.5" }: { value: number; className?: string }) {
  return (
    <>
      {[1, 2, 3, 4, 5].map((n) => {
        const fill = value >= n - 0.25 ? 1 : value >= n - 0.75 ? 0.5 : 0;
        return (
          <span key={n} className={cn("relative inline-block", className)}>
            <Star className={cn("absolute inset-0 fill-slate-200 text-slate-200", className)} />
            {fill > 0 && (
              <span className="absolute inset-0 overflow-hidden" style={{ width: `${fill * 100}%` }}>
                <Star className={cn("fill-accent text-accent", className)} />
              </span>
            )}
          </span>
        );
      })}
    </>
  );
}
