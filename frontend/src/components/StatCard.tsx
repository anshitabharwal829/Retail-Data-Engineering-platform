import type { Kpi } from "@/lib/types";
import { compact, money } from "@/lib/format";
import { Sparkline } from "./Sparkline";

interface StatCardProps {
  kpi: Kpi | null;
  label: string;
  loading?: boolean;
  priorYearLabel: string;
}

function fmt(kpi: Kpi, v: number): string {
  if (kpi.format === "money") return money(v);
  if (kpi.format === "decimal") return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return compact(v);
}

export function StatCard({ kpi, label, loading = false, priorYearLabel }: StatCardProps) {
  if (loading || !kpi) {
    return (
      <article className="card stat" aria-busy="true" aria-label={`${label} loading`}>
        <div className="skeleton" style={{ height: 22, width: "40%" }} />
        <div className="skeleton" style={{ height: 30, width: "55%", marginTop: 12 }} />
        <div className="skeleton" style={{ height: 56, marginTop: 14 }} />
      </article>
    );
  }
  const up = kpi.delta !== null && kpi.delta >= 0;
  return (
    <article className="card stat" aria-label={kpi.label}>
      <div className="stat__top">
        <div>
          <h2 className="stat__label">{kpi.label}</h2>
          <p className="stat__value">{fmt(kpi, kpi.value)}</p>
        </div>
        <div className="stat__py">
          <span>PY: {kpi.prior !== null ? fmt(kpi, kpi.prior) : "—"}</span>
          {kpi.delta !== null && (
            <span className={up ? "trend trend--up" : "trend trend--down"}>
              {Math.abs(kpi.delta).toFixed(2)}% <span aria-hidden="true">{up ? "▲" : "▼"}</span>
              <span className="sr-only">{up ? "up" : "down"}</span> vs {priorYearLabel}
            </span>
          )}
        </div>
      </div>
      <Sparkline data={kpi.series} id={kpi.key} label={`${kpi.label} by month, trend line`} />
    </article>
  );
}
