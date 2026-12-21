import { useId, useState } from "react";
import { Bar, CartesianGrid, ComposedChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Metric, MonthPoint } from "@/lib/types";
import { compact, money } from "@/lib/format";

const TABS: { key: Metric; label: string }[] = [
  { key: "sales", label: "Sales" },
  { key: "quantity", label: "Quantity" },
  { key: "orders", label: "Orders" },
];
const FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

interface ShapeProps { x?: number; y?: number; width?: number; height?: number }

function Lollipop({ x = 0, y = 0, width = 0, height = 0 }: ShapeProps) {
  const cx = x + width / 2;
  return (
    <g>
      <rect x={cx - 2} y={y} width={4} height={Math.max(height, 0)} rx={2} fill="#8b2fe0" />
      <circle cx={cx} cy={y} r={9} fill="#8b2fe0" />
    </g>
  );
}

/** Round axis bounds to a 1/2/5 x 10^n step so ticks read cleanly at any magnitude. */
function niceScale(min: number, max: number): { lo: number; hi: number; ticks: number[] } {
  const raw = Math.max((max - min) / 3, 1e-9);
  const pow = 10 ** Math.floor(Math.log10(raw));
  const f = raw / pow;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow;
  const lo = Math.max(Math.floor(min / step) * step, 0);
  const hi = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let t = lo + step; t <= hi + step / 1000; t += step) ticks.push(t);
  return { lo, hi, ticks };
}

export function MonthTabs({ value, onChange }: { value: Metric; onChange: (m: Metric) => void }) {
  const base = useId();
  return (
    <div role="tablist" aria-label="Metric" className="tabs">
      {TABS.map((t) => (
        <button
          key={t.key}
          id={`${base}-${t.key}`}
          role="tab"
          type="button"
          aria-selected={value === t.key}
          className={value === t.key ? "tabs__tab is-on" : "tabs__tab"}
          onClick={() => onChange(t.key)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function MonthChart({ data, metric }: { data: MonthPoint[]; metric: Metric }) {
  const rows = data.map((d, i) => ({ ...d, full: FULL[i] }));
  const fmt = (v: number) => (metric === "sales" ? money(v, 1) : compact(v, 0));
  const vals = data.map((d) => d[metric]);
  const { lo, hi, ticks } = niceScale(Math.min(...vals) * 0.8, Math.max(...vals) * 1.05);
  return (
    <div className="month" role="img" aria-label={`${metric} by month`}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 520, height: 230 }}>
        <ComposedChart data={rows} margin={{ top: 14, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="transparent" />
          <XAxis dataKey="month" axisLine={false} tickLine={false} tick={{ fill: "#e7e4f2", fontSize: 11 }} interval={0} />
          <YAxis
            domain={[lo, hi]}
            ticks={ticks}
            axisLine={false}
            tickLine={false}
            width={44}
            tick={{ fill: "#e7e4f2", fontSize: 11 }}
            tickFormatter={fmt}
          />
          <Tooltip
            cursor={false}
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <div className="tip">
                  <strong>{String((payload[0].payload as { full?: string }).full ?? label)}</strong>
                  <span>{fmt(Number(payload[0].value))}</span>
                </div>
              ) : null
            }
          />
          <Bar dataKey={metric} shape={<Lollipop />} isAnimationActive={false} maxBarSize={20} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
