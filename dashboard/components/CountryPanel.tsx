import type { CountryRow } from "@/lib/types";
import { moneyFull, pct } from "@/lib/format";
import { DataTable, type Column } from "./DataTable";
import { Globe } from "./Globe";

export function CountryPanel({ rows }: { rows: CountryRow[] }) {
  const max = Math.max(...rows.map((r) => r.sales), 1);
  const columns: Column<CountryRow>[] = [
    { key: "country", header: "Country [Top 5]", sortValue: (r) => r.country, render: (r) => r.country },
    {
      key: "share",
      header: "Sales %",
      sortValue: (r) => r.share,
      render: (r) => (
        <span className="share">
          <span>{pct(r.share)}</span>
          <span className="share__pie" style={{ background: `conic-gradient(#8b2fe0 ${r.share}%, #dba8e8 0)` }} aria-hidden="true" />
        </span>
      ),
    },
    {
      key: "sales",
      header: "Total Sales",
      sortValue: (r) => r.sales,
      render: (r) => (
        <span className="total">
          <span>{moneyFull(r.sales)}</span>
          <span className="total__bar" style={{ width: `${(r.sales / max) * 64}px` }} aria-hidden="true" />
        </span>
      ),
    },
  ];
  return (
    <div className="country">
      <div className="country__globe"><Globe countries={rows} /></div>
      <DataTable caption="Top countries by sales" columns={columns} rows={rows} rowKey={(r) => r.country} defaultSort={{ key: "sales", dir: "desc" }} />
    </div>
  );
}
