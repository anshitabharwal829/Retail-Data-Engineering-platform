import { Star } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

const WORDS = ["", "Poor", "Fair", "Good", "Very good", "Excellent"];

/** A radio group drawn as stars: arrow keys move, hover previews. */
export function StarInput({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  const [hover, setHover] = useState(0);
  const shown = hover || value;
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium text-slate-700">Your rating</legend>
      <div className="flex items-center gap-3">
        <div className="flex" onMouseLeave={() => setHover(0)}>
          {[1, 2, 3, 4, 5].map((n) => (
            <label key={n} className="cursor-pointer p-0.5" onMouseEnter={() => setHover(n)}>
              <input
                type="radio"
                name="rating"
                value={n}
                checked={value === n}
                onChange={() => onChange(n)}
                className="peer sr-only"
              />
              <span className="sr-only">{n} {n === 1 ? "star" : "stars"} ({WORDS[n]})</span>
              <Star
                aria-hidden
                className={cn(
                  "size-8 rounded transition-transform peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500",
                  n <= shown ? "scale-105 fill-amber-500 text-amber-500" : "fill-slate-100 text-slate-300",
                )}
              />
            </label>
          ))}
        </div>
        <span aria-hidden className="text-sm font-medium text-slate-600">{WORDS[shown]}</span>
      </div>
    </fieldset>
  );
}
