import { CheckCircle2, ChevronDown, ChevronRight, XCircle } from "lucide-react";
import { Fragment, useState } from "react";

import { usePipelineRejections, usePipelineRuns } from "@/api/lake";
import { formatCount, formatDuration, formatIST } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Section } from "@/pages/admin/DataPlatform";
import type { PipelineRunDetail, PipelineStage } from "@/types/lake";

/** What a rule id means (docs/data-dictionary.md). */
const RULES: Record<string, string> = {
  R01: "missing key", R02: "unknown customer, product or order", R03: "bad quantity", R04: "negative amount",
  R05: "order status not allowed", R06: "payment status not allowed", R07: "bad or out-of-range timestamp",
  R09: "missing amount", R11: "real email domain", R12: "negative stock", ENC01: "encoding damage",
  SCH01: "wrong type or malformed record", SCH02: "required value missing", SCH03: "value not allowed",
};

function StatusPill({ status }: { status: string }) {
  const ok = status === "SUCCESS";
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", ok ? "bg-green-50 text-success" : "bg-red-50 text-danger")}>
      {ok ? <CheckCircle2 className="size-3.5" aria-hidden /> : <XCircle className="size-3.5" aria-hidden />} {status}
    </span>
  );
}

function StageBreakdown({ stages }: { stages: PipelineStage[] }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {stages.map((s) => (
        <div key={s.stage} className="rounded-xl border border-border bg-slate-50 p-3">
          <p className="mb-2 flex items-center justify-between text-sm font-semibold capitalize">
            {s.stage} <span className="text-xs font-normal text-muted-foreground">{s.duration === null ? "" : formatDuration(s.duration)} · checks {s.checks_passed}/{s.checks_total} · {s.status}</span>
          </p>
          <table className="w-full text-xs">
            <tbody>
              {Object.entries(s.datasets).map(([name, counts]) => (
                <tr key={name} className="border-t border-border/70">
                  <td className="py-1 pr-2 font-medium">{name}</td>
                  <td className="py-1 text-right text-muted-foreground">
                    {Object.entries(counts).filter(([, v]) => typeof v === "number").map(([k, v]) => `${k} ${formatCount(Number(v))}`).join(" · ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

function RunsTable({ runs }: { runs: PipelineRunDetail[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th className="pb-2 font-medium">Run</th><th className="pb-2 font-medium">Status</th><th className="pb-2 font-medium">Mode</th>
            <th className="pb-2 font-medium">Started</th><th className="pb-2 text-right font-medium">Duration</th>
            <th className="pb-2 text-right font-medium">Records</th><th className="pb-2 text-right font-medium">Rejected</th>
            <th className="pb-2 text-right font-medium">Checks</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <Fragment key={r.run_id}>
              <tr className="border-t border-border">
                <td className="py-2">
                  <button type="button" aria-expanded={open === r.run_id} onClick={() => setOpen(open === r.run_id ? null : r.run_id)}
                    className="inline-flex items-center gap-1 font-mono text-xs font-medium text-brand hover:text-brand-800">
                    {open === r.run_id ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
                    {r.run_id}
                  </button>
                </td>
                <td className="py-2"><StatusPill status={r.status} /></td>
                <td className="py-2">{r.mode}{r.from_stage && r.from_stage !== "cleaning" && r.from_stage !== "ingestion" ? ` (from ${r.from_stage})` : ""}</td>
                <td className="py-2 text-muted-foreground">{formatIST(r.started_at)}</td>
                <td className="py-2 text-right tabular-nums">{formatDuration(r.duration)}</td>
                <td className="py-2 text-right tabular-nums">{formatCount(r.records_processed)}</td>
                <td className="py-2 text-right tabular-nums">{formatCount(r.rejected)}</td>
                <td className="py-2 text-right tabular-nums">{r.checks_passed}/{r.checks_total}</td>
              </tr>
              {open === r.run_id && (
                <tr>
                  <td colSpan={8} className="pb-4">
                    {r.error && <p role="alert" className="mb-3 rounded-xl bg-red-50 p-3 text-sm text-danger">{r.error}</p>}
                    <StageBreakdown stages={r.stages} />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function PipelineMonitor() {
  const runs = usePipelineRuns(10);
  const rejections = usePipelineRejections();
  return (
    <section>
      <h1 className="mb-1 text-3xl font-bold">Pipeline monitor</h1>
      <p className="mb-6 text-sm text-muted-foreground">The last runs of the data pipeline (from the lake's audit trail, logs/audit.jsonl). Open a run to see its stages.</p>
      <div className="grid gap-6">
        <Section query={runs} title="Recent runs" empty="No runs yet: python -m pipeline --all" height={200}>
          {(rows) => <RunsTable runs={rows} />}
        </Section>
        <Section query={rejections} title="Rejected rows" description="The current processed data: rows in and out per dataset, rejects by rule" height={160}>
          {(rows) => (
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr><th className="pb-2 font-medium">Dataset</th><th className="pb-2 text-right font-medium">Input</th><th className="pb-2 text-right font-medium">Valid</th>
                  <th className="pb-2 text-right font-medium">Rejected</th><th className="pb-2 text-right font-medium">Duplicates</th><th className="pb-2 pl-4 font-medium">Most common reasons</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((d) => (
                  <tr key={d.dataset}>
                    <td className="py-2 font-medium">{d.dataset}</td>
                    <td className="py-2 text-right tabular-nums">{formatCount(d.input)}</td>
                    <td className="py-2 text-right tabular-nums">{formatCount(d.valid)}</td>
                    <td className="py-2 text-right tabular-nums">{formatCount(d.rejected)}</td>
                    <td className="py-2 text-right tabular-nums">{formatCount(d.duplicates)}</td>
                    <td className="py-2 pl-4 text-xs text-muted-foreground">
                      {Object.keys(d.by_rule).length === 0 ? "none" : Object.entries(d.by_rule).slice(0, 3)
                        .map(([rule, n]) => `${rule}${RULES[rule] ? ` (${RULES[rule]})` : ""}: ${formatCount(n)}`).join(" · ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>
      </div>
    </section>
  );
}
