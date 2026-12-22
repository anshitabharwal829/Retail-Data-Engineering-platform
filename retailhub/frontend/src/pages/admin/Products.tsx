import { Download, Plus, Upload } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { downloadCsv, useAdminProducts, useImportProducts } from "@/api/admin";
import { useCategories } from "@/api/catalog";
import { errorMessage } from "@/api/client";
import { FormError } from "@/components/layout/FormField";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { formatINR } from "@/lib/format";
import type { ImportReport } from "@/types/admin";
import type { CategoryNode } from "@/types/catalog";

const PAGE = 25;

/** Categories as a flat list for a select, children indented under their parent. */
export function flatCategories(nodes: CategoryNode[] = [], depth = 0): { id: number; label: string }[] {
  return nodes.flatMap((n) => [{ id: n.id, label: `${"— ".repeat(depth)}${n.name}` }, ...flatCategories(n.children, depth + 1)]);
}

function ImportPanel({ onClose }: { onClose: () => void }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [csv, setCsv] = useState<string | null>(null);
  const [fileName, setFileName] = useState("");
  const [report, setReport] = useState<ImportReport | null>(null);
  const importer = useImportProducts();

  async function choose(file: File | undefined) {
    setReport(null);
    if (!file) return;
    setFileName(file.name);
    setCsv(await file.text());
  }

  function run(dryRun: boolean) {
    if (csv === null) return;
    importer.mutate({ csv, dryRun }, { onSuccess: setReport });
  }

  const checked = report?.dry_run && report.errors.length === 0;

  return (
    <div className="mb-5 rounded-2xl border border-brand-200 bg-brand-50/60 p-5 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">Import products from CSV</h2>
          <p className="text-muted-foreground">
            Same columns as the export: one row per variant. New SKUs are created, existing ones updated. The stock
            column is the new total; the difference is logged as an adjustment. Nothing is saved if any row has an error.
          </p>
        </div>
        <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <input ref={fileInput} type="file" accept=".csv,text/csv" className="sr-only" id="import-file" onChange={(e) => void choose(e.target.files?.[0])} />
        <Button variant="outline" size="sm" onClick={() => fileInput.current?.click()}>Choose file</Button>
        <span className="text-muted-foreground">{fileName || "No file chosen"}</span>
        <Button size="sm" variant="soft" disabled={csv === null || importer.isPending} onClick={() => run(true)}>Check file</Button>
        <Button size="sm" disabled={!checked || importer.isPending} onClick={() => run(false)}>Import</Button>
      </div>
      {importer.isError && <FormError message={errorMessage(importer.error)} />}
      {report && (
        <div role="status" className="mt-4 rounded-xl bg-white p-4 ring-1 ring-border">
          {report.errors.length > 0 ? (
            <>
              <p className="font-semibold text-danger">{report.errors.length} problem{report.errors.length === 1 ? "" : "s"} found. Nothing was saved.</p>
              <ul className="mt-2 max-h-48 list-disc overflow-auto pl-5 text-danger">
                {report.errors.map((e) => <li key={e}>{e}</li>)}
              </ul>
            </>
          ) : (
            <p className={report.dry_run ? "text-ink" : "font-semibold text-success"}>
              {report.dry_run ? "The file looks good. Importing will create" : "Imported:"} {report.products_created} product(s) and {report.variants_created} variant(s),
              and update {report.products_updated} product(s) and {report.variants_updated} variant(s).
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default function AdminProducts() {
  const [params, setParams] = useSearchParams();
  const products = useAdminProducts(params);
  const categories = useCategories();
  const [importing, setImporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const offset = Number(params.get("offset") ?? 0) || 0;

  function set(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("offset" in changes)) next.delete("offset");
    setParams(next);
  }

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    set({
      q: String(f.get("q") ?? "").trim(),
      category_id: String(f.get("category_id") ?? ""),
      status: String(f.get("status") ?? ""),
      low_stock: f.get("low_stock") ? "true" : "",
    });
  }

  async function exportAll() {
    setExportError(null);
    try {
      await downloadCsv("/admin/products/export");
    } catch (error) {
      setExportError(errorMessage(error));
    }
  }

  const data = products.data;

  return (
    <section>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold">Products</h1>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => void exportAll()}><Download className="size-4" aria-hidden /> Export CSV</Button>
          <Button variant="outline" size="sm" onClick={() => setImporting(!importing)} aria-expanded={importing}><Upload className="size-4" aria-hidden /> Import CSV</Button>
          <Button size="sm" asChild><Link to="/admin/products/new"><Plus className="size-4" aria-hidden /> New product</Link></Button>
        </div>
      </div>
      {exportError && <FormError message={exportError} />}
      {importing && <ImportPanel onClose={() => setImporting(false)} />}

      <form onSubmit={filter} key={params.toString()} className="mb-5 flex flex-wrap items-end gap-3 rounded-2xl border border-border/70 bg-white p-4 shadow-card">
        <div className="grid gap-1">
          <label htmlFor="q" className="text-xs font-medium">Name, SKU or brand</label>
          <Input id="q" name="q" defaultValue={params.get("q") ?? ""} className="h-10 w-56" />
        </div>
        <div className="grid gap-1">
          <label htmlFor="category_id" className="text-xs font-medium">Category</label>
          <Select id="category_id" name="category_id" defaultValue={params.get("category_id") ?? ""} className="h-10 w-52">
            <option value="">All categories</option>
            {flatCategories(categories.data).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </Select>
        </div>
        <div className="grid gap-1">
          <label htmlFor="status" className="text-xs font-medium">Status</label>
          <Select id="status" name="status" defaultValue={params.get("status") ?? ""} className="h-10 w-36">
            <option value="">Any</option>
            <option value="active">Active</option>
            <option value="inactive">Hidden</option>
          </Select>
        </div>
        <label className="flex h-10 items-center gap-2 text-sm">
          <input type="checkbox" name="low_stock" defaultChecked={params.get("low_stock") === "true"} className="size-4 accent-brand" /> Low stock only
        </label>
        <Button type="submit" variant="outline">Filter</Button>
      </form>

      {products.isError && <FormError message={errorMessage(products.error)} />}
      <div className="relative overflow-x-auto rounded-2xl border border-border/70 bg-white shadow-card">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <tr>
              <th className="p-3">Product</th>
              <th className="p-3">Category</th>
              <th className="p-3 text-right">Price</th>
              <th className="p-3 text-right">Stock</th>
              <th className="p-3">Status</th>
            </tr>
          </thead>
          <tbody aria-busy={products.isFetching}>
            {data?.items.map((p) => (
              <tr key={p.id} className="border-t border-border transition-colors hover:bg-brand-50/40">
                <td className="p-3">
                  <div className="flex items-center gap-3">
                    {p.image_url ? <img src={p.image_url} alt="" className="size-10 shrink-0 rounded-lg bg-muted object-cover" /> : <span className="size-10 shrink-0 rounded-lg bg-muted" />}
                    <div className="min-w-0">
                      <Link to={`/admin/products/${p.id}`} className="font-semibold text-brand hover:text-brand-800">{p.name}</Link>
                      <p className="text-xs text-muted-foreground">{p.sku}{p.brand ? ` · ${p.brand}` : ""} · {p.variant_count} variant{p.variant_count === 1 ? "" : "s"}</p>
                    </div>
                  </div>
                </td>
                <td className="p-3">{p.category_name}</td>
                <td className="p-3 text-right tabular-nums">
                  <span className="font-semibold">{formatINR(p.current_price)}</span>
                  {p.current_price !== p.base_price && <span className="block text-xs text-muted-foreground line-through">{formatINR(p.base_price)}</span>}
                </td>
                <td className="p-3 text-right tabular-nums">
                  {p.total_stock}
                  {p.low_stock_variants > 0 && <span className="block text-xs font-medium text-warning">{p.low_stock_variants} low</span>}
                </td>
                <td className="p-3">
                  <div className="flex flex-wrap gap-1">
                    <Badge tone={p.is_active ? "success" : "neutral"}>{p.is_active ? "Active" : "Hidden"}</Badge>
                    {p.is_featured && <Badge tone="brand">Featured</Badge>}
                  </div>
                </td>
              </tr>
            ))}
            {data && data.items.length === 0 && (
              <tr><td colSpan={5} className="p-8 text-center text-muted-foreground">No products match these filters.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {data && data.total > PAGE && (
        <nav aria-label="Pages" className="mt-4 flex items-center justify-end gap-3 text-sm">
          <span>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => set({ offset: String(Math.max(0, offset - PAGE)) })}>Previous</Button>
          <Button variant="outline" size="sm" disabled={offset + PAGE >= data.total} onClick={() => set({ offset: String(offset + PAGE) })}>Next</Button>
        </nav>
      )}
    </section>
  );
}
