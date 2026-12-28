import { ArrowDownRight, ArrowUpRight, type LucideIcon, Minus } from "lucide-react";
import { type ReactNode, useId, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";

/*
 * Chart colours. One series = brand indigo. The status donut uses the validated
 * categorical slots in a fixed order (checked with the dataviz palette validator,
 * wrap-around pair included); colour follows the status, never its rank.
 */
const SERIES = "#4338ca";
const GRID = "#e2e8f0";
const AXIS = "#64748b";
const SURFACE = "#ffffff";

/** Axis labels in the Indian way: ₹900, ₹2K, ₹1.5L (lakh), ₹2Cr (crore). */
export function compactINR(value: number): string {
  const steps: [number, string][] = [[1e7, "Cr"], [1e5, "L"], [1e3, "K"]];
  for (const [size, unit] of steps) {
    if (Math.abs(value) >= size) return `₹${Number((value / size).toFixed(1))}${unit}`;
  }
  return `₹${value}`;
}
const dayLabel = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });

/** "2026-12-22" (already an IST day) -> "22 Dec" */
export const shortDay = (isoDay: string) => dayLabel.format(new Date(`${isoDay}T00:00:00Z`));

export function ChartCard({ title, description, action, children, className }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-2xl border border-border/70 bg-white p-5 shadow-card", className)}>
      <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {description && <p className="text-xs text-muted-foreground">{description}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

/** A headline number with the change against a comparison value. */
export function StatTile({ label, value, previous, current, icon: Icon, compareLabel = "yesterday", higherIsBetter = true }: {
  label: string;
  value: string;
  current?: number;
  previous?: number;
  icon: LucideIcon;
  compareLabel?: string;
  higherIsBetter?: boolean;
}) {
  let delta: ReactNode = null;
  if (current !== undefined && previous !== undefined) {
    const diff = current - previous;
    const pct = previous ? Math.round((diff / previous) * 100) : null;
    const good = diff === 0 ? null : (diff > 0) === higherIsBetter;
    const Arrow = diff > 0 ? ArrowUpRight : diff < 0 ? ArrowDownRight : Minus;
    delta = (
      <p className={cn("mt-1 inline-flex items-center gap-1 text-xs font-medium", good === null ? "text-muted-foreground" : good ? "text-success" : "text-danger")}>
        <Arrow className="size-3.5" aria-hidden />
        {diff === 0 ? "Same as" : pct === null ? (diff > 0 ? "Up from 0" : "Down") : `${pct > 0 ? "+" : ""}${pct}% vs`} {compareLabel}
      </p>
    );
  }
  return (
    <div className="rounded-2xl border border-border/70 bg-white p-5 shadow-card">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        {label}
        <span className="grid size-8 place-items-center rounded-lg bg-brand-50 text-brand"><Icon className="size-4" aria-hidden /></span>
      </div>
      <p className="mt-2 text-2xl font-bold tabular-nums">{value}</p>
      {delta}
    </div>
  );
}

function TooltipBox({ title, rows }: { title: string; rows: [string, string][] }) {
  return (
    <div className="rounded-xl border border-border bg-white px-3 py-2 text-xs shadow-pop">
      <p className="mb-1 font-semibold text-ink">{title}</p>
      {rows.map(([k, v]) => (
        <p key={k} className="flex justify-between gap-4 text-slate-600"><span>{k}</span><span className="font-medium tabular-nums text-ink">{v}</span></p>
      ))}
    </div>
  );
}

/** A table copy of a chart, for screen readers and anyone who wants the exact numbers. */
function DataTable({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="mt-3">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)} className="text-xs font-medium text-brand hover:text-brand-800">
        {open ? "Hide table" : "Show as table"}
      </button>
      <div id={id} hidden={!open} className="mt-2 max-h-64 overflow-auto rounded-xl border border-border">
        <table className="w-full text-left text-xs">
          <caption className="sr-only">{caption}</caption>
          <thead className="sticky top-0 bg-slate-50 text-slate-500">
            <tr>{head.map((h, i) => <th key={h} className={cn("p-2 font-semibold", i > 0 && "text-right")}>{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={String(row[0])} className="border-t border-border">
                {row.map((cell, i) => <td key={i} className={cn("p-2", i > 0 && "text-right tabular-nums")}>{cell}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Revenue per day: one series, a 2px line over a soft fill, crosshair tooltip. */
export function RevenueChart({ data, height = 260 }: { data: { date: string; revenue: string; orders: number }[]; height?: number }) {
  const points = data.map((d) => ({ ...d, value: Number(d.revenue) }));
  const fill = useId().replace(/:/g, "");
  return (
    <>
      <div style={{ height }} role="img" aria-label={`Revenue per day from ${shortDay(data[0]?.date ?? "")} to ${shortDay(data.at(-1)?.date ?? "")}`}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <defs>
              <linearGradient id={fill} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={SERIES} stopOpacity={0.18} />
                <stop offset="100%" stopColor={SERIES} stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="date" tickFormatter={shortDay} tick={{ fill: AXIS, fontSize: 12 }} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={24} />
            <YAxis tickFormatter={(v: number) => compactINR(v)} tick={{ fill: AXIS, fontSize: 12 }} tickLine={false} axisLine={false} width={64} />
            <Tooltip
              cursor={{ stroke: AXIS, strokeDasharray: "3 3" }}
              content={({ active, payload }) => {
                const p = active && payload?.[0]?.payload;
                return p ? <TooltipBox title={shortDay(p.date)} rows={[["Revenue", formatINR(p.revenue)], ["Orders", String(p.orders)]]} /> : null;
              }}
            />
            <Area type="monotone" dataKey="value" stroke={SERIES} strokeWidth={2} fill={`url(#${fill})`} activeDot={{ r: 5, stroke: SURFACE, strokeWidth: 2 }} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <DataTable caption="Revenue per day" head={["Day", "Orders", "Revenue"]} rows={data.map((d) => [shortDay(d.date), d.orders, formatINR(d.revenue)])} />
    </>
  );
}

/** Revenue per month as columns, with each month's change from the one before in the tooltip. */
export function MonthlyRevenueChart({ data, height = 260 }: { data: { label: string; revenue: number; orders: number; growth: number | null }[]; height?: number }) {
  return (
    <>
      <div style={{ height }} role="img" aria-label={data.map((d) => `${d.label}: ${formatINR(d.revenue)}`).join("; ")}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="label" tick={{ fill: AXIS, fontSize: 12 }} tickLine={false} axisLine={{ stroke: GRID }} />
            <YAxis tickFormatter={(v: number) => compactINR(v)} tick={{ fill: AXIS, fontSize: 12 }} tickLine={false} axisLine={false} width={64} />
            <Tooltip
              cursor={{ fill: "#eef2ff" }}
              content={({ active, payload }) => {
                const p = active && payload?.[0]?.payload;
                return p ? (
                  <TooltipBox title={p.label} rows={[["Revenue", formatINR(p.revenue)], ["Orders", p.orders.toLocaleString("en-IN")],
                    ["Change", p.growth === null ? "–" : `${p.growth > 0 ? "+" : ""}${p.growth}%`]]} />
                ) : null;
              }}
            />
            <Bar dataKey="revenue" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={64} isAnimationActive={false}>
              <LabelList dataKey="revenue" position="top" formatter={(v) => compactINR(Number(v))} style={{ fill: "#0f172a", fontSize: 12, fontWeight: 600 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <DataTable caption="Revenue per month" head={["Month", "Orders", "Revenue", "Change"]}
        rows={data.map((d) => [d.label, d.orders.toLocaleString("en-IN"), formatINR(d.revenue), d.growth === null ? "–" : `${d.growth}%`])} />
    </>
  );
}

/** Horizontal bars for a ranking: one series, so no legend; the values are written at the bar ends. */
export function RankedBars({ data, valueLabel = "Revenue", format = (v: number) => formatINR(v), emptyText = "No sales in this period." }: {
  data: { label: string; value: number; detail?: string }[];
  valueLabel?: string;
  format?: (v: number) => string;
  emptyText?: string;
}) {
  if (data.length === 0) return <p className="py-10 text-center text-sm text-muted-foreground">{emptyText}</p>;
  const height = data.length * 40 + 8;
  return (
    <div style={{ height }} role="img" aria-label={data.map((d) => `${d.label}: ${format(d.value)}`).join("; ")}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 0, right: 72, bottom: 0, left: 0 }} barCategoryGap={10}>
          <XAxis type="number" hide domain={[0, "dataMax"]} />
          <YAxis
            type="category"
            dataKey="label"
            width={150}
            tickLine={false}
            axisLine={false}
            tick={({ x, y, payload }: { x: number | string; y: number | string; payload: { value: string } }) => (
              // One line, cut short; the full name is in the tooltip
              <text x={Number(x) - 8} y={Number(y)} dy={4} textAnchor="end" fill="#334155" fontSize={12}>
                {payload.value.length > 22 ? `${payload.value.slice(0, 21)}…` : payload.value}
              </text>
            )}
          />
          <Tooltip
            cursor={{ fill: "#eef2ff" }}
            content={({ active, payload }) => {
              const p = active && payload?.[0]?.payload;
              return p ? <TooltipBox title={p.label} rows={[[valueLabel, format(p.value)], ...(p.detail ? [["", p.detail] as [string, string]] : [])]} /> : null;
            }}
          />
          <Bar dataKey="value" fill={SERIES} radius={[0, 4, 4, 0]} maxBarSize={22} isAnimationActive={false}>
            <LabelList dataKey="value" position="right" formatter={(v) => format(Number(v))} style={{ fill: "#0f172a", fontSize: 12, fontWeight: 600 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

const STATUS_GROUPS = [
  { key: "awaiting", label: "Awaiting", statuses: ["pending", "confirmed"], color: "#257de0" },
  { key: "processing", label: "Processing", statuses: ["processing"], color: "#f47230" },
  { key: "shipped", label: "Shipped", statuses: ["shipped"], color: "#00b894" },
  { key: "delivered", label: "Delivered", statuses: ["delivered"], color: "#008a17" },
  { key: "returns", label: "Returns & refunds", statuses: ["refund_requested", "returned", "refunded"], color: "#ee7fac" },
  { key: "cancelled", label: "Cancelled", statuses: ["cancelled"], color: "#f2a600" },
];

/** Orders by status: six groups at most, with a labelled legend that doubles as the table. */
export function StatusDonut({ counts }: { counts: { status: string; count: number }[] }) {
  const by = Object.fromEntries(counts.map((c) => [c.status, c.count]));
  const groups = STATUS_GROUPS.map((g) => ({ ...g, value: g.statuses.reduce((n, s) => n + (by[s] ?? 0), 0) }));
  const total = groups.reduce((n, g) => n + g.value, 0);
  if (total === 0) return <p className="py-10 text-center text-sm text-muted-foreground">No orders in this period.</p>;
  const shown = groups.filter((g) => g.value > 0);
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row">
      <div className="relative size-44 shrink-0" role="img" aria-label={shown.map((g) => `${g.label}: ${g.value}`).join("; ")}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={shown} dataKey="value" nameKey="label" innerRadius="62%" outerRadius="100%" stroke={SURFACE} strokeWidth={2} startAngle={90} endAngle={-270} isAnimationActive={false}>
              {shown.map((g) => <Cell key={g.key} fill={g.color} />)}
            </Pie>
            <Tooltip
              content={({ active, payload }) => {
                const p = active && payload?.[0]?.payload;
                return p ? <TooltipBox title={p.label} rows={[["Orders", String(p.value)], ["Share", `${Math.round((p.value / total) * 100)}%`]]} /> : null;
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div><p className="text-2xl font-bold tabular-nums">{total}</p><p className="text-xs text-muted-foreground">orders</p></div>
        </div>
      </div>
      <ul className="grid w-full gap-1.5 text-sm" aria-label="Orders by status">
        {groups.map((g) => (
          <li key={g.key} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: g.color }} />
            <span className="flex-1 text-slate-700">{g.label}</span>
            <span className="font-semibold tabular-nums">{g.value}</span>
            <span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{Math.round((g.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
