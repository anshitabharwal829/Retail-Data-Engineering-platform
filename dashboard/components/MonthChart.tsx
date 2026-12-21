"use client";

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
  const fmt = (v: number) => (metric === "sales" ? money(v, 0) : compact(v, 0));
  const vals = data.map((d) => d[metric]);
  const step = metric === "sales" ? 10000 : metric === "quantity" ? 100 : 50;
  const lo = Math.max(Math.floor((Math.min(...vals) * 0.8) / step) * step, 0);
  const hi = Math.ceil((Math.max(...vals) * 1.05) / step) * step;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / step) * step + (lo % step === 0 ? step : 0); t <= hi; t += step) ticks.push(t);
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
