import { useState } from "react";
import { CategoryBars } from "@/components/CategoryBars";
import { ChartCard } from "@/components/ChartCard";
import { CountryPanel } from "@/components/CountryPanel";
import { DonutChart } from "@/components/DonutCard";
import { Header } from "@/components/Header";
import { MonthChart, MonthTabs } from "@/components/MonthChart";
import { StatCard } from "@/components/StatCard";
import { useDashboard } from "@/hooks/useDashboard";
import type { Metric } from "@/lib/types";

const SEGMENT_COLORS = { "Low-Value": "#8b2fe0", "Mid-Value": "#4a1a8a", "High-Value": "#7b6cf0" };
const QUARTER_COLORS = { Q1: "#8b2fe0", Q2: "#4a1a8a", Q3: "#7b6cf0", Q4: "#dba8e8" };
const KPI_LABELS = ["Sales", "Quantity Sold", "Orders", "Average Order Value"];

export default function App() {
  const [metric, setMetric] = useState<Metric>("sales");
  const { status, data, error, filters, year, country, setYear, setCountry, retry } = useDashboard();
  const card = { status, error, onRetry: retry } as const;

  return (
    <main className="page">
      <Header
        year={year ?? 0}
        onYear={setYear}
        country={country}
        onCountry={setCountry}
        countries={filters?.countries ?? []}
        years={filters?.years ?? []}
      />

      <div className="kpis">
        {KPI_LABELS.map((label, i) =>
          status === "error" ? (
            <div key={label} className="card stat state" role="alert">
              <p>{label}: unavailable</p>
              <button type="button" className="btn" onClick={retry}>Retry</button>
            </div>
          ) : (
            <StatCard
              key={label}
              label={label}
              kpi={status === "ready" && data ? data.kpis[i] : null}
              loading={status !== "ready"}
              priorYearLabel={String((year ?? 0) - 1)}
            />
          ),
        )}
      </div>

      <div className="grid">
        <ChartCard title="Sales by Category" className="g-category" {...card}>
          {data && <CategoryBars items={data.categories} />}
        </ChartCard>

        <ChartCard title="Sales by Month" className="g-month" actions={<MonthTabs value={metric} onChange={setMetric} />} {...card}>
          {data && <MonthChart data={data.months} metric={metric} />}
        </ChartCard>

        <ChartCard title="Sales by Country" className="g-country" {...card}>
          {data && <CountryPanel rows={data.countries} />}
        </ChartCard>

        <div className="g-dual">
          <ChartCard title="Sales by Customer Segment" className="g-segment" {...card}>
            {data && <DonutChart data={data.segments} colors={SEGMENT_COLORS} label="Sales by customer segment" />}
          </ChartCard>
          <ChartCard title="Sales by Quarter" className="g-quarter" {...card}>
            {data && <DonutChart data={data.quarters} colors={QUARTER_COLORS} label="Sales by quarter" />}
          </ChartCard>
        </div>
      </div>
    </main>
  );
}
