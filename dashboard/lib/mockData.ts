/**
 * Single source of mock data. Replace `fetchDashboard` with a real API call
 * (same signature, same DashboardData shape) to go live.
 */
import type { CountryRow, DashboardData, Kpi, MonthPoint, NamedValue, Year } from "./types";

const MONTHS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];

/** Yearly totals. 2023 + 2022 are taken from the reference screenshot. */
const YEARLY: Record<number, { sales: number; quantity: number; orders: number }> = {
  2021: { sales: 395000, quantity: 4100, orders: 2650 },
  2022: { sales: 427870, quantity: 4354, orders: 2783 },
  2023: { sales: 468250, quantity: 4410, orders: 2837 },
  2024: { sales: 497000, quantity: 4580, orders: 2950 },
  2025: { sales: 531000, quantity: 4720, orders: 3060 },
};

/** Relative monthly shape for 2023 sales (from the reference), normalised later. */
const MONTH_SHAPE = [47, 41, 39, 42, 43, 34, 32, 44, 38, 30, 43, 39];

const CATEGORY_SHARE: NamedValue[] = [
  { name: "Clothing", value: 105 },
  { name: "Home", value: 67 },
  { name: "Electronics", value: 65 },
  { name: "Sports", value: 53 },
  { name: "Toys", value: 50 },
  { name: "Books", value: 48 },
  { name: "Beauty", value: 45 },
  { name: "Grocery", value: 36 },
];

const SEGMENT_SHARE: NamedValue[] = [
  { name: "Low-Value", value: 245.64 },
  { name: "Mid-Value", value: 147.76 },
  { name: "High-Value", value: 74.85 },
];

const QUARTER_SHARE: NamedValue[] = [
  { name: "Q1", value: 126 },
  { name: "Q2", value: 118 },
  { name: "Q3", value: 113 },
  { name: "Q4", value: 111 },
];

export const COUNTRIES: { name: string; weight: number }[] = [
  { name: "United States", weight: 119113.26 },
  { name: "India", weight: 87419.23 },
  { name: "United Kingdom", weight: 37197.67 },
  { name: "Germany", weight: 33408.33 },
  { name: "Brazil", weight: 31080.58 },
  { name: "Canada", weight: 24000 },
  { name: "Australia", weight: 19500 },
  { name: "France", weight: 17000 },
];
export const COUNTRY_NAMES = COUNTRIES.map((c) => c.name);

/** Small deterministic PRNG so server and client render identically. */
function rng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function series(year: number, salt: number, total: number, wobble: number): number[] {
  const r = rng(year * 31 + salt);
  const raw = MONTH_SHAPE.map((v) => v * (1 + (r() - 0.5) * wobble));
  const sum = raw.reduce((a, b) => a + b, 0);
  return raw.map((v) => (v / sum) * total);
}

function scaleTo(items: NamedValue[], total: number): NamedValue[] {
  const sum = items.reduce((a, b) => a + b.value, 0);
  return items.map((i) => ({ name: i.name, value: (i.value / sum) * total }));
}

interface Totals {
  sales: number;
  quantity: number;
  orders: number;
}

function totalsFor(year: number, countryFactor: number): Totals {
  const t = YEARLY[year];
  return { sales: t.sales * countryFactor, quantity: t.quantity * countryFactor, orders: t.orders * countryFactor };
}

function delta(cur: number, prior: number | null): number | null {
  return prior && prior > 0 ? ((cur - prior) / prior) * 100 : null;
}

export function buildDashboard(year: Year, country: string): DashboardData {
  const allWeight = COUNTRIES.reduce((a, c) => a + c.weight, 0);
  const found = COUNTRIES.find((c) => c.name === country);
  const factor = found ? found.weight / allWeight : 1;
  const cur = totalsFor(year, factor);
  const prev = totalsFor(year - 1, factor);

  const salesSeries = series(year, 1, cur.sales, 0.1);
  const qtySeries = series(year, 2, cur.quantity, 0.22);
  const orderSeries = series(year, 3, cur.orders, 0.28);
  const aovSeries = salesSeries.map((s, i) => s / Math.max(orderSeries[i], 1));

  const curAov = cur.sales / cur.orders;
  const prevAov = prev.sales / prev.orders;

  const kpis: Kpi[] = [
    { key: "sales", label: "Sales", value: cur.sales, prior: prev.sales, delta: delta(cur.sales, prev.sales), series: salesSeries, format: "money" },
    { key: "quantity", label: "Quantity Sold", value: cur.quantity, prior: prev.quantity, delta: delta(cur.quantity, prev.quantity), series: qtySeries, format: "number" },
    { key: "orders", label: "Orders", value: cur.orders, prior: prev.orders, delta: delta(cur.orders, prev.orders), series: orderSeries, format: "number" },
    { key: "aov", label: "Average Order Value", value: curAov, prior: prevAov, delta: delta(curAov, prevAov), series: aovSeries, format: "decimal" },
  ];

  const months: MonthPoint[] = MONTHS.map((m, i) => ({
    month: m,
    sales: salesSeries[i],
    quantity: qtySeries[i],
    orders: orderSeries[i],
  }));

  const topCountries: CountryRow[] = (found ? [found] : COUNTRIES.slice(0, 5)).map((c) => ({
    country: c.name,
    sales: (c.weight / allWeight) * cur.sales * (found ? 1 : 1),
    share: 0,
  }));
  const topSum = topCountries.reduce((a, c) => a + c.sales, 0);
  // Match the reference: the % column is each country's share of the listed rows.
  const countries = topCountries.map((c) => ({ ...c, share: (c.sales / topSum) * 100 }));

  return {
    kpis,
    categories: scaleTo(CATEGORY_SHARE, cur.sales),
    months,
    segments: scaleTo(SEGMENT_SHARE, cur.sales),
    quarters: scaleTo(QUARTER_SHARE, cur.sales),
    countries,
  };
}

/** Swap this for a real request. `mode` lets you preview states: ?state=error|empty|loading */
export async function fetchDashboard(year: Year, country: string, mode: string | null): Promise<DashboardData> {
  await new Promise((r) => setTimeout(r, mode === "loading" ? 60_000 : 500));
  if (mode === "error") throw new Error("Could not reach the analytics service.");
  const data = buildDashboard(year, country);
  if (mode === "empty") return { ...data, categories: [], months: [], segments: [], quarters: [], countries: [] };
  return data;
}
