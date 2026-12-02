"use client";

import { useEffect, useState } from "react";
import { Download, FileText } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { formatAbsolute } from "@/lib/format";

type Availability = ApiSchemas["ReportAvailability"];
type SavedReport = ApiSchemas["BrandReportRead"];
type SectionKey = Availability["sections"][number]["key"];

export function BrandReportDialog({ brandId }: { brandId: string }) {
  const [open, setOpen] = useState(false);
  return <>
    <Button variant="outline" size="sm" onClick={() => setOpen(true)}><Download className="size-4" />Export report</Button>
    {open && <ReportDialog key={brandId} brandId={brandId} close={() => setOpen(false)} />}
  </>;
}

function ReportDialog({ brandId, close }: { brandId: string; close: () => void }) {
  const [available, setAvailable] = useState<Availability | null>(null);
  const [history, setHistory] = useState<SavedReport[]>([]);
  const [audience, setAudience] = useState("");
  const [mode, setMode] = useState<"summary" | "full" | "custom">("summary");
  const [sections, setSections] = useState<SectionKey[]>([]);
  const [format, setFormat] = useState<"pdf" | "md">("pdf");
  const [working, setWorking] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [hasMore, setHasMore] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([api.reportOptions(brandId, audience || undefined), api.listReports(brandId)])
      .then(([options, reports]) => {
        if (!active) return;
        setAvailable(options);
        setSections(options.sections.filter(s => s.available).map(s => s.key));
        setHistory(reports);
        setHasMore(reports.length === 25);
      }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Could not load reports."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [brandId, audience]);

  async function download(report: SavedReport, kind: "pdf" | "md") {
    const blob = await api.downloadReport(brandId, report.id, kind);
    const url = URL.createObjectURL(blob);
    try {
      const link = document.createElement("a");
      link.href = url;
      link.download = `commercial-report-${report.id}.${kind}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } finally { window.setTimeout(() => URL.revokeObjectURL(url), 1000); }
  }

  async function create() {
    setWorking(true);
    setError("");
    try {
      const selected = mode === "custom" ? sections : available?.sections.filter(s => s.available).map(s => s.key) ?? [];
      const report = await api.createReport(brandId, { detail: mode === "summary" ? "summary" : "full", audience: audience || null, sections: selected });
      setHistory(current => [report, ...current.filter(r => r.id !== report.id)]);
      await download(report, format);
      toast.success("Report downloaded. Your analyses and credits are unchanged.");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not export this report."); }
    finally { setWorking(false); }
  }

  async function downloadSaved(report: SavedReport, kind: "pdf" | "md") {
    setWorking(true);
    setError("");
    try { await download(report, kind); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not download this report."); }
    finally { setWorking(false); }
  }

  async function older() {
    setWorking(true);
    try {
      const next = await api.listReports(brandId, history.length);
      setHistory(current => [...current, ...next]);
      setHasMore(next.length === 25);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not load older reports."); }
    finally { setWorking(false); }
  }

  const anyAvailable = available?.sections.some(s => s.available);
  return <Dialog open onOpenChange={next => { if (!next && !working) close(); }}>
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Export your commercial research</DialogTitle>
        <DialogDescription>A dated report you can read, share or reuse elsewhere. Uses saved analyses only. Exports are included and use no analysis credits.</DialogDescription>
      </DialogHeader>
      {error && <p role="alert" className="rounded-lg border border-red-400/30 bg-red-500/5 p-3 text-sm text-red-200">{error}</p>}
      {loading && <p role="status" className="text-sm text-muted-foreground">Loading available analyses…</p>}
      {available && <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-2 text-sm"><span className="font-medium">Audience</span>
            <select aria-label="Report audience" value={audience} disabled={loading || working} onChange={e => { setLoading(true); setError(""); setAudience(e.target.value); }} className="h-10 w-full rounded-lg border border-border bg-background px-3 text-sm">
              <option value="">All available audiences</option>
              {available.audiences.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
          <label className="space-y-2 text-sm"><span className="font-medium">Format</span>
            <select aria-label="Report format" value={format} disabled={working} onChange={e => setFormat(e.target.value as "pdf" | "md")} className="h-10 w-full rounded-lg border border-border bg-background px-3 text-sm">
              <option value="pdf">PDF — read and share</option><option value="md">Markdown — reuse and edit</option>
            </select>
          </label>
        </div>
        <fieldset disabled={working || loading} className="space-y-2">
          <legend className="mb-2 text-sm font-medium">What to include</legend>
          <div className="grid gap-2 sm:grid-cols-3">{([
            ["summary", "Summary", "Key findings and sources"], ["full", "Full report", "All available detail"], ["custom", "Choose sections", "Only what you need"],
          ] as const).map(([value, title, hint]) => <label key={value} className={`cursor-pointer rounded-xl border p-3 ${mode === value ? "border-violet-400/60 bg-violet-500/10" : "border-border"}`}>
            <span className="flex items-center gap-2 text-sm font-medium"><input className="accent-violet-500" type="radio" name="report-mode" value={value} checked={mode === value} onChange={() => setMode(value)} />{title}</span>
            <span className="mt-1 block text-xs text-muted-foreground">{hint}</span>
          </label>)}</div>
          <div className="space-y-2 rounded-xl border border-border p-3">{available.sections.map(section => <label key={section.key} className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1 accent-violet-500" disabled={mode !== "custom" || !section.available} checked={section.available && (mode !== "custom" || sections.includes(section.key))}
              onChange={e => setSections(current => e.target.checked ? [...current, section.key] : current.filter(k => k !== section.key))} />
            <span className={!section.available ? "text-muted-foreground" : ""}>{section.title}{!section.available && <span className="block text-xs">{section.reason}</span>}</span>
          </label>)}</div>
        </fieldset>
        {!anyAvailable && <p className="text-sm text-muted-foreground">No analyses are ready yet. You can export as soon as product knowledge, an audience map or market research is available. You do not need to generate an email.</p>}
        <Button className="w-full sm:w-auto" disabled={loading || working || !anyAvailable || (mode === "custom" && sections.length === 0)} onClick={create}>
          <Download className="size-4" />{working ? "Preparing download…" : `Download ${format === "pdf" ? "PDF" : "Markdown"}`}
        </Button>
      </div>}
      <div className="space-y-3 border-t border-border pt-4">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><FileText className="size-4" />Saved reports</h3>
        <p className="text-xs text-muted-foreground">Each report keeps the findings and source dates from when it was created. Updating your research does not change older reports.</p>
        {history.length === 0 && !loading && <p className="text-sm text-muted-foreground">Your exported reports will appear here.</p>}
        {history.map(report => <div key={report.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border p-3">
          <div className="min-w-0 flex-1"><p className="text-sm font-medium">{report.options.detail === "summary" ? "Summary" : "Full report"} · {formatAbsolute(report.created_at)}</p>
            <p className="mt-1 text-xs text-muted-foreground">{report.options.audience || "All available audiences"}</p>
            <p className="mt-1 text-xs text-muted-foreground">{report.section_titles.join(" · ")}</p></div>
          <div className="flex gap-2"><Button variant="outline" size="sm" disabled={working} onClick={() => downloadSaved(report, "pdf")}>PDF</Button><Button variant="outline" size="sm" disabled={working} onClick={() => downloadSaved(report, "md")}>Markdown</Button></div>
        </div>)}
        {hasMore && <Button variant="outline" size="sm" disabled={working} onClick={older}>Older reports</Button>}
      </div>
    </DialogContent>
  </Dialog>;
}
