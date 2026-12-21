export type Year = 2022 | 2023 | 2024 | 2025;
export const YEARS: Year[] = [2022, 2023, 2024, 2025];

export type Metric = "sales" | "quantity" | "orders";

export interface Kpi {
  key: "sales" | "quantity" | "orders" | "aov";
  label: string;
  value: number;
  prior: number | null;
  /** % change vs prior year; null when there is no prior value */
  delta: number | null;
  series: number[];
  format: "money" | "number" | "decimal";
}

export interface NamedValue {
  name: string;
  value: number;
}

export interface MonthPoint {
  month: string;
  sales: number;
  quantity: number;
  orders: number;
}

export interface CountryRow {
  country: string;
  sales: number;
  share: number;
}

export interface DashboardData {
  kpis: Kpi[];
  categories: NamedValue[];
  months: MonthPoint[];
  segments: NamedValue[];
  quarters: NamedValue[];
  countries: CountryRow[];
}

export type LoadStatus = "loading" | "error" | "empty" | "ready";
