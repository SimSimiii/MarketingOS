"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Mail, RefreshCw } from "lucide-react";

import { PageHeader, Shell } from "@/components/shell";
import { Badge, Button, Card } from "@/components/ui";
import { api, type SupportRequest, type SupportStatus } from "@/lib/api";

const PAGE_SIZE = 25;
const CATEGORIES: Record<SupportRequest["category"], string> = {
  problem: "Problem report", access: "Access or quota", data: "Data or privacy", deletion: "Deletion request", question: "Question or feedback",
};

export default function SupportPage() { return <Shell><SupportInbox /></Shell>; }

function SupportInbox() {
  const [status, setStatus] = useState<SupportStatus | "">("open");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<{ items: SupportRequest[]; total: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try { setData(await api.supportRequests(status, offset, PAGE_SIZE)); }
    catch (failure) { setData(null); setError(failure instanceof Error ? failure.message : "Could not load support requests."); }
    finally { setLoading(false); }
  }, [status, offset]);

  useEffect(() => {
    const timer = setTimeout(load, 0);
    return () => clearTimeout(timer);
  }, [load]);

  async function changeStatus(ticket: SupportRequest) {
    setBusy(ticket.id);
    setError("");
    try {
      await api.updateSupportRequest(ticket.id, ticket.status === "open" ? "resolved" : "open");
      if (data?.items.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE));
      else await load();
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Could not update this request."); }
    finally { setBusy(null); }
  }

  return (
    <>
      <PageHeader title="Support inbox" description="Reports, access questions and data requests from customer accounts. Reply to the customer and record resolution after handling the request." action={<Button onClick={load} disabled={loading || busy !== null}><RefreshCw className="size-4" aria-hidden="true" />Refresh</Button>} />
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2" role="group" aria-label="Request status">
          {(["open", "resolved", ""] as const).map((value) => <Button key={value} variant={value === status ? "primary" : "ghost"} aria-pressed={value === status} disabled={loading || busy !== null} onClick={() => { setOffset(0); setStatus(value); }}>{value === "open" ? "Open" : value === "resolved" ? "Resolved" : "All requests"}</Button>)}
        </div>
        {data && !loading && <span className="text-sm text-muted">{data.total} {data.total === 1 ? "request" : "requests"}</span>}
      </div>
      {error && <p role="alert" className="mb-4 rounded-lg border border-danger/35 bg-danger/10 p-3 text-sm text-danger">{error}</p>}
      {loading ? <p role="status" className="text-sm text-muted">Loading support requests…</p> : data && (
        <div className="space-y-4">
          {data.items.length === 0 && <Card><p className="text-sm text-muted">No {status || "matching"} requests.</p></Card>}
          {data.items.map((ticket) => (
            <Card key={ticket.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold">{CATEGORIES[ticket.category]}</h2><Badge tone={ticket.status === "resolved" ? "ok" : ticket.category === "deletion" ? "warn" : "violet"}>{ticket.status === "open" ? "Open" : "Resolved"}</Badge></div><Link href={`/users/${ticket.user_id}/`} className="mt-1 block break-all text-sm text-violet-soft hover:underline">{ticket.name ? `${ticket.name} · ${ticket.email}` : ticket.email}</Link><p className="mt-1 text-xs text-muted">{new Date(ticket.created_at).toLocaleString()}</p></div>
                <div className="flex flex-wrap gap-2"><a href={`mailto:${encodeURIComponent(ticket.email).replace(/%40/g, "@")}?subject=${encodeURIComponent(`MarketingOS support – ${ticket.id}`)}`} className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm hover:border-violet/45"><Mail className="size-4" aria-hidden="true" />Reply by email</a><Button onClick={() => void changeStatus(ticket)} disabled={busy !== null}>{busy === ticket.id ? "Saving…" : ticket.status === "open" ? "Mark resolved" : "Reopen"}</Button></div>
              </div>
              <p className="mt-4 whitespace-pre-wrap break-words rounded-lg border border-line bg-bg p-4 text-sm leading-relaxed">{ticket.message}</p>
              {ticket.category === "deletion" && ticket.status === "open" && <p className="mt-3 text-xs text-warn">Confirm the requested scope with the customer and remove the relevant data before closing the request. Account closure by itself retains workspace records.</p>}
              <p className="mt-3 break-all text-xs text-muted">Reference {ticket.id}{ticket.resolved_at && ` · Resolved ${new Date(ticket.resolved_at).toLocaleString()}`}</p>
            </Card>
          ))}
          {data.total > PAGE_SIZE && <div className="flex items-center justify-between gap-2"><Button disabled={offset === 0 || busy !== null} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</Button><p className="text-xs text-muted">{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</p><Button disabled={offset + PAGE_SIZE >= data.total || busy !== null} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</Button></div>}
        </div>
      )}
    </>
  );
}
