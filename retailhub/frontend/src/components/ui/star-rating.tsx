import { Star } from "lucide-react";

import { cn } from "@/lib/utils";

/** Shows nothing until there are real reviews (reviews arrive in phase A5). */
export function StarRating({ average, count, className }: { average?: number | null; count?: number | null; className?: string }) {
  if (!count || average == null) return null;
  return (
    <p className={cn("flex items-center gap-1 text-xs text-muted-foreground", className)}>
      <span className="flex" aria-hidden>
        {[1, 2, 3, 4, 5].map((n) => (
          <Star key={n} className={cn("size-3.5", n <= Math.round(average) ? "fill-accent text-accent" : "fill-slate-200 text-slate-200")} />
        ))}
      </span>
      <span className="sr-only">Rated {average.toFixed(1)} out of 5,</span>
      <span>({count})</span>
    </p>
  );
}
