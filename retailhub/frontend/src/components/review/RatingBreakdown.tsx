import { Stars } from "@/components/ui/star-rating";
import { cn } from "@/lib/utils";
import type { RatingSummary } from "@/types/engagement";

interface Props {
  summary: RatingSummary;
  active: number | null;
  onPick: (stars: number | null) => void;
}

/** Average plus a 5★→1★ bar chart. Each row is a button that filters the reviews below. */
export function RatingBreakdown({ summary, active, onPick }: Props) {
  const average = Number(summary.average ?? 0);
  return (
    <div className="grid gap-5">
      <div className="flex items-center gap-4">
        <p className="text-5xl font-extrabold tracking-tight text-ink">{summary.count ? average.toFixed(1) : "–"}</p>
        <div>
          <p className="flex" aria-hidden><Stars value={average} className="size-5" /></p>
          <p className="mt-1 text-sm text-muted-foreground">
            {summary.count === 0 ? "No reviews yet" : `Based on ${summary.count} ${summary.count === 1 ? "review" : "reviews"}`}
          </p>
          {summary.count > 0 && <p className="sr-only">Average {average.toFixed(1)} out of 5 stars.</p>}
        </div>
      </div>

      {summary.count > 0 && (
        <ul aria-label="Reviews by star rating" className="grid gap-1.5">
          {[5, 4, 3, 2, 1].map((stars) => {
            const n = summary.distribution[String(stars)] ?? 0;
            const share = summary.count ? n / summary.count : 0;
            const pressed = active === stars;
            return (
              <li key={stars}>
                <button
                  type="button"
                  disabled={n === 0}
                  aria-pressed={pressed}
                  onClick={() => onPick(pressed ? null : stars)}
                  title={`${Math.round(share * 100)}% of reviews`}
                  className={cn(
                    "group grid w-full grid-cols-[2.5rem_1fr_2.5rem] items-center gap-3 rounded-lg px-2 py-1 text-sm transition-colors",
                    "enabled:hover:bg-accent-soft disabled:cursor-default",
                    pressed && "bg-accent-soft ring-1 ring-amber-300",
                  )}
                >
                  <span className="text-left font-medium text-slate-700">
                    {stars}<span aria-hidden> ★</span><span className="sr-only"> stars:</span>
                  </span>
                  <span aria-hidden className="h-2 overflow-hidden rounded-full bg-slate-100">
                    {/* 4px rounded end, anchored at the left baseline */}
                    <span
                      className="block h-full rounded-r-[4px] bg-amber-600 transition-[width] duration-500"
                      style={{ width: `${share * 100}%` }}
                    />
                  </span>
                  <span className="text-right tabular-nums text-slate-600">
                    {n}<span className="sr-only"> {n === 1 ? "review" : "reviews"}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {active && (
        <button type="button" onClick={() => onPick(null)} className="justify-self-start text-sm font-semibold text-brand hover:text-brand-800">
          Show all ratings
        </button>
      )}
    </div>
  );
}
