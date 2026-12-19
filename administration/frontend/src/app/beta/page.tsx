"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";

import { PageHeader, Shell } from "@/components/shell";
import { Badge, Button, Empty, Notice, Select } from "@/components/ui";
import { api, type BetaTesterProgress, type BetaTracking } from "@/lib/api";
import { compact, formatDateTime } from "@/lib/format";

const preparationLabels: Record<string, string> = {
  not_started: "Not started", website_added: "Website added", brief_created: "Brief created",
  brief_ready: "Brief ready", interrupted: "Interrupted", offer_review: "Offer review needed",
  audience_review: "Audience choice needed", running: "Preparing", last_saved_running: "Last saved in progress",
  needs_evidence: "More evidence needed",
};
const stepLabels: Record<string, string> = {
  sources: "Sources", product: "Product facts", offer_review: "Offer review", alternatives: "Competitors",
  buyers: "Audiences", fit: "Buyer fit", audience_review: "Audience choice", brief: "Email brief",
};
const emailLabels: Record<string, string> = {
  not_started: "Not started", writing: "Writing", paused: "Paused", interrupted: "Interrupted",
  review_required: "Review pending", ready: "Delivered", ready_with_suggestions: "Delivered · suggestions",
  correction_required: "Delivered · correction needed", brief_created: "Brief created",
};
const usabilityLabels = { ready_to_use: "Ready to use", needs_changes: "Needs changes", would_not_use: "Would not use" };
const interestLabels = { yes: "Yes", maybe: "Maybe, depending on price", no: "No", too_early: "Too early to tell" };

function progressTone(state: string): "ok" | "warn" | "neutral" | "violet" {
  if (["brief_ready", "ready", "ready_with_suggestions", "active"].includes(state)) return "ok";
  if (["interrupted", "paused", "review_required", "correction_required", "needs_evidence", "offer_review", "audience_review", "expired", "suspended"].includes(state)) return "warn";
  return ["running", "writing", "last_saved_running", "brief_created", "website_added"].includes(state) ? "violet" : "neutral";
}

function duration(seconds: number | null): string {
  if (seconds === null) return "—";
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m`;
  return `${Math.floor(seconds / 86400)}d ${Math.floor(seconds % 86400 / 3600)}h`;
}

function modelCost(cost: number | null): string {
  if (cost === null) return "—";
  if (cost < 0.0001 && cost > 0) return "< $0.0001";
  return cost.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 4 });
}

export default function BetaTrackingPage() { return <Shell wide><BetaTrackingBody /></Shell>; }

function BetaTrackingBody() {
  const [data, setData] = useState<BetaTracking | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [access, setAccess] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try { setData(await api.betaTracking()); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Could not load beta tracking."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);

  const testers = data?.testers ?? [];
  const visible = testers.filter((tester) => (!access || tester.access === access)
    && `${tester.name || ""} ${tester.email}`.toLowerCase().includes(search.trim().toLowerCase()));
  const metrics = [
    ["Invited", testers.length], ["Accepted", testers.filter((row) => row.accepted_at).length],
    ["First email delivered", testers.filter((row) => row.first_email_at).length],
    ["Export or copy", testers.filter((row) => row.downloads + row.copies > 0).length],
    ["Feedback received", testers.filter((row) => row.feedback).length],
    ["Second campaign", testers.filter((row) => row.second_campaign_at).length],
  ] as const;

  return <>
    <PageHeader title="Private beta tracking" description="Follow invited testers from access to their first email and their next campaign."
      action={<Button onClick={load} disabled={loading}><RefreshCw className="size-4" aria-hidden="true" /> {loading ? "Refreshing…" : "Refresh"}</Button>} />
    {data && <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        {metrics.map(([label, count]) => <div key={label} className="rounded-xl border border-line bg-surface p-3.5">
          <p className="text-xs text-muted">{label}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{count}</p>
        </div>)}
      </div>
      <div className="my-5 flex flex-wrap items-end gap-3">
        <label className="block min-w-0 flex-1 basis-64 text-xs text-muted">Search testers
          <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name or email" className="mt-1.5 block w-full rounded-lg border border-line bg-bg px-3 py-2 text-sm text-fg" />
        </label>
        <Select label="Access" value={access} onChange={setAccess}>
          <option value="">All testers</option><option value="invited">Invited</option><option value="active">Active</option><option value="expired">Expired</option><option value="suspended">Suspended</option>
        </Select>
        <p className="pb-2 text-xs text-muted">Updated {formatDateTime(data.updated_at)}</p>
      </div>
    </>}
    <Notice>{error}</Notice>
    {loading && !data ? <Empty>Loading beta progress…</Empty> : data && <>
      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full min-w-[84rem] text-left text-sm">
          <thead className="border-b border-line text-xs text-muted">
            <tr>{["Tester / access", "Preparation", "First email", "Exports", "Feedback", "Second campaign", "Delays", "Consumption"].map((label, index) => <th key={label} className={`px-3 py-3 font-medium ${index === 0 ? "sticky left-0 z-10 bg-surface" : ""}`}>{label}</th>)}</tr>
          </thead>
          <tbody>{visible.map((row) => <TesterRow key={row.user_id} row={row} />)}</tbody>
        </table>
        {!visible.length && <Empty>{testers.length ? "No tester matches these filters." : "Invite a tester from Accounts to start tracking the beta."}</Empty>}
      </div>
      <div className="mt-4 space-y-1 text-xs leading-relaxed text-muted">
        <p>Exports count downloads initiated and successful whole-email or body copies recorded by MarketingOS. Earlier unrecorded actions remain unknown.</p>
        <p>Delays use elapsed time between saved milestones. A second campaign is a different email campaign after the first delivery; restarting the first run does not count.</p>
        <p>Job allowance covers all admitted beta work. Model tokens and estimated USD costs come from saved usage receipts; some calls and local jobs lack a recorded price or usage. These estimates are separate from subscription charges.</p>
      </div>
    </>}
  </>;
}

function TesterRow({ row }: { row: BetaTesterProgress }) {
  const accessLabel = { invited: "Invited", active: "Active", expired: "Expired", suspended: "Suspended" }[row.access];
  return <tr className="border-b border-line/60 align-top last:border-0 hover:bg-white/3">
    <td className="sticky left-0 z-10 min-w-48 bg-surface px-3 py-4">
      <Link href={`/users/${row.user_id}/`} className="break-words font-medium text-violet-soft hover:underline">{row.name || row.email}</Link>
      <p className="mt-0.5 break-all text-xs text-muted">{row.email}</p>
      <div className="my-2"><Badge tone={progressTone(row.access)}>{accessLabel}</Badge></div>
      <p className="text-xs text-muted">Invited {formatDateTime(row.invited_at)}</p>
      {row.accepted_at && <p className="text-xs text-muted">Accepted {formatDateTime(row.accepted_at)}</p>}
      <p className="text-xs text-muted">Ends {formatDateTime(row.expires_at)}</p>
      <p className="mt-1 text-xs text-muted">Last activity {formatDateTime(row.last_activity_at)}</p>
    </td>
    <td className="min-w-36 space-y-1 px-3 py-4">
      <Badge tone={progressTone(row.preparation_state)}>{preparationLabels[row.preparation_state] || "Unknown"}</Badge>
      {!!row.preparation_active_steps.length && <p className="text-xs text-muted">{row.preparation_active_steps.map((step) => stepLabels[step] || step).join(" · ")}</p>}
      {row.preparation_started_at && <p className="text-xs text-muted">Started {formatDateTime(row.preparation_started_at)}</p>}
      {row.preparation_finished_at && <p className="text-xs text-muted">Brief {formatDateTime(row.preparation_finished_at)}</p>}
    </td>
    <td className="min-w-36 space-y-1 px-3 py-4">
      <Badge tone={progressTone(row.first_email_state)}>{emailLabels[row.first_email_state] || "Unknown"}</Badge>
      {row.first_email_at && <p className="text-xs text-muted">{formatDateTime(row.first_email_at)}</p>}
    </td>
    <td className="min-w-32 space-y-1 px-3 py-4">
      {row.downloads + row.copies ? <><p className="tabular-nums">{row.downloads} {row.downloads === 1 ? "download" : "downloads"}</p><p className="tabular-nums">{row.copies} {row.copies === 1 ? "copy" : "copies"}</p><p className="text-xs text-muted">First {formatDateTime(row.first_export_at)}</p></> : <p className="text-xs text-muted">None recorded</p>}
      {row.draft_exports > 0 && <p className="text-xs text-warn">{row.draft_exports} draft exports</p>}
      {row.unknown_exports > 0 && <p className="text-xs text-muted">{row.unknown_exports} exports with unknown review status</p>}
      {row.first_ready_export_at && <p className="text-xs text-muted">First reviewed export {formatDateTime(row.first_ready_export_at)}</p>}
    </td>
    <td className="min-w-44 space-y-1 px-3 py-4">
      {row.feedback ? <><Badge tone="ok">Received</Badge><p className="font-medium">{usabilityLabels[row.feedback.usability]}</p><p className="text-xs text-muted">Paid interest: {interestLabels[row.feedback.paid_interest]}</p>
        {row.feedback.improvement && <p className="line-clamp-2 break-words text-xs text-muted" title={row.feedback.improvement}>{row.feedback.improvement}</p>}
        <p className="text-xs text-muted">{formatDateTime(row.feedback.submitted_at)}</p></> : <p className="text-xs text-muted">{row.first_email_at ? "Awaiting feedback" : "Not yet available"}</p>}
    </td>
    <td className="min-w-36 space-y-1 px-3 py-4">
      <Badge tone={progressTone(row.second_campaign_state)}>{emailLabels[row.second_campaign_state] || "Unknown"}</Badge>
      {row.second_campaign_at && <p className="text-xs text-muted">{formatDateTime(row.second_campaign_at)}</p>}
    </td>
    <td className="min-w-36 space-y-1 px-3 py-4 text-xs tabular-nums">
      <p className="text-muted">Invite to accept <span className="text-fg">{duration(row.activation_seconds)}</span></p>
      <p className="text-muted">Accept to email <span className="text-fg">{duration(row.first_email_seconds)}</span></p>
      <p className="text-muted">Prep to email <span className="text-fg">{duration(row.preparation_to_email_seconds)}</span></p>
      <p className="text-muted">Delivered run <span className="text-fg">{duration(row.generation_seconds)}</span></p>
    </td>
    <td className="min-w-36 space-y-1 px-3 py-4 tabular-nums">
      <p className="font-medium">{row.jobs_used} / {row.job_limit} jobs</p>
      {row.job_limit > 0 && <div className="h-1 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-violet" style={{width: `${Math.min(100, row.jobs_used / row.job_limit * 100)}%`}} /></div>}
      <p className="text-xs text-muted">{row.recorded_tokens > 0 ? compact(row.recorded_tokens) : "—"} recorded tokens</p>
      <p className="text-xs text-muted">{modelCost(row.estimated_model_cost_usd)} estimated API cost incl. recorded web searches</p>
      {row.missing_cost_receipts > 0 && <p className="text-xs text-warn">Partial cost coverage · requests without receipts</p>}
    </td>
  </tr>;
}
