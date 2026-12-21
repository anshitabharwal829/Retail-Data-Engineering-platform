import type { NamedValue } from "@/lib/types";
import { money } from "@/lib/format";

/** Horizontal pill bars, sorted high to low, value label at the end. */
export function CategoryBars({ items }: { items: NamedValue[] }) {
  const sorted = [...items].sort((a, b) => b.value - a.value);
  const max = sorted[0]?.value ?? 1;
  return (
    <ul className="hbars" aria-label="Sales by category">
      {sorted.map((it) => (
        <li key={it.name} className="hbars__row">
          <span className="hbars__name">{it.name}</span>
          <span className="hbars__track">
            <span className="hbars__bar" style={{ width: `${(it.value / max) * 100}%` }} />
          </span>
          <span className="hbars__val">{money(it.value, 0)}</span>
        </li>
      ))}
    </ul>
  );
}
