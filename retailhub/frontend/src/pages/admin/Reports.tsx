import { Download } from "lucide-react";
import { type FormEvent, useState } from "react";

import { downloadCsv, useExportTables } from "@/api/admin";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";

import { istDate } from "./Analytics";

export default function AdminReports() {
  const tables = useExportTables();
  const [table, setTable] = useState("orders");
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const chosen = tables.data?.find((t) => t.name === table);

  async function download(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const from = String(f.get("date_from") ?? "");
    const to = String(f.get("date_to") ?? "");
    if (from && to && from > to) return setStatus({ ok: false, text: "The start date is after the end date." });
    setBusy(true);
    setStatus(null);
    try {
      const name = await downloadCsv(`/admin/export/${table}`, {
        date_from: from || undefined,
        date_to: to || undefined,
        date_field: from || to ? String(f.get("date_field") ?? "created_at") : undefined,
      });
      setStatus({ ok: true, text: `Downloaded ${name}.` });
    } catch (error) {
      setStatus({ ok: false, text: errorMessage(error) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1 className="mb-1 text-3xl font-bold">Reports</h1>
      <p className="mb-6 text-sm text-muted-foreground">
        Export any table as CSV, for a spreadsheet or the data platform. Dates are IST days and both ends are included.
        Times in the file are UTC (ending in Z). Password hashes are never exported.
      </p>

      {tables.isError && <FormError message={errorMessage(tables.error)} />}
      <form onSubmit={(e) => void download(e)} className="grid max-w-3xl gap-4 rounded-2xl border border-border/70 bg-white p-5 shadow-card sm:grid-cols-2">
        <div className="grid gap-1.5 sm:col-span-2">
          <label htmlFor="table" className="text-sm font-medium">Table</label>
          <Select id="table" value={table} onChange={(e) => setTable(e.target.value)}>
            {tables.data?.map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}
          </Select>
          {chosen && <p className="text-xs text-muted-foreground">Columns: {chosen.columns.join(", ")}</p>}
        </div>

        {chosen && chosen.date_fields.length > 0 ? (
          <>
            <div className="grid gap-1.5">
              <label htmlFor="date_from" className="text-sm font-medium">From</label>
              <Input id="date_from" name="date_from" type="date" max={istDate()} />
            </div>
            <div className="grid gap-1.5">
              <label htmlFor="date_to" className="text-sm font-medium">To</label>
              <Input id="date_to" name="date_to" type="date" max={istDate()} />
            </div>
            <div className="grid gap-1.5 sm:col-span-2">
              <label htmlFor="date_field" className="text-sm font-medium">Filter dates by</label>
              <Select id="date_field" name="date_field" defaultValue="created_at" key={table}>
                {chosen.date_fields.map((f) => <option key={f} value={f}>{f === "created_at" ? "When the row was created" : "When the row last changed"} ({f})</option>)}
              </Select>
              <p className="text-xs text-muted-foreground">Leave both dates empty for every row.</p>
            </div>
          </>
        ) : (
          chosen && <p className="text-sm text-muted-foreground sm:col-span-2">This table has no date column, so every row is exported.</p>
        )}

        <div className="sm:col-span-2">
          <Button type="submit" disabled={busy || !chosen}><Download className="size-4" aria-hidden /> {busy ? "Preparing…" : "Download CSV"}</Button>
          {status && <p role="status" className={status.ok ? "mt-3 text-sm text-success" : "mt-3 text-sm text-danger"}>{status.text}</p>}
        </div>
      </form>
    </section>
  );
}
