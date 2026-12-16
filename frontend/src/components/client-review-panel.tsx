"use client";

import { useEffect, useState } from "react";
import { Copy, ExternalLink, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import type { GeneratedAsset } from "@/lib/types";

export function ClientReviewPanel({ executionId, asset, onUseFeedback }: {
  executionId: string;
  asset: GeneratedAsset;
  onUseFeedback: (feedback: string) => void;
}) {
  const { id, title, content, content_html } = asset;
  const [link, setLink] = useState<ApiSchemas["ClientReviewLink"] | null | undefined>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api.invalidate();
    api.getClientReviewLink(executionId, id)
      .then((value) => { if (active) setLink(value); })
      .catch(() => { if (active) setError("Could not load the review status."); });
    return () => { active = false; };
  }, [executionId, id, title, content, content_html]);

  async function act(action: "create" | "revoke" | "refresh") {
    setBusy(true);
    setError("");
    try {
      if (action === "create") {
        setLink(await api.createClientReviewLink(executionId, id));
      } else {
        if (action === "revoke") await api.revokeClientReviewLink(executionId, id);
        api.invalidate();
        setLink(await api.getClientReviewLink(executionId, id));
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not update the review link.");
    } finally {
      setBusy(false);
    }
  }

  const url = link?.token ? `${window.location.origin}/review/#${link.token}` : "";
  const status = link?.decision === "approved" ? "Approved" : link?.decision === "changes_requested"
    ? "Changes requested" : "Awaiting review";

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Review link copied");
    } catch {
      toast.error("Select the review link and copy it manually.");
    }
  }

  return (
    <section aria-label="Client review" className="mb-5 space-y-3 rounded-xl border bg-card p-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Client review</h3>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("refresh")}>
          <RefreshCw aria-hidden="true" /> Refresh response
        </Button>
      </header>
      <p className="text-sm text-muted-foreground">Anyone with the link can review this version and respond.</p>
      {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
      {link === undefined && !error && <p role="status" className="text-sm">Loading review status…</p>}
      {link && (
        <div className="space-y-2" aria-live="polite">
          <div className="flex flex-wrap gap-2">
            {(link.decision || link.token) && <Badge variant="secondary">{status}</Badge>}
            {link.outdated && <Badge variant="outline">Previous email version</Badge>}
            {!link.active && <Badge variant="outline">Link revoked</Badge>}
          </div>
          {link.feedback && (
            <p className="whitespace-pre-wrap break-words rounded-lg bg-muted/40 p-3 text-sm">{link.feedback}</p>
          )}
          {link.feedback && !link.outdated && (
            <Button size="sm" variant="secondary" onClick={() => onUseFeedback(link.feedback)}>Use feedback in Adjust</Button>
          )}
        </div>
      )}
      {url ? (
        <div className="flex flex-wrap gap-2">
          <Input aria-label="Review link" readOnly value={url} onFocus={(event) => event.target.select()} className="min-w-0 flex-1 basis-52" />
          <Button size="sm" variant="outline" onClick={() => void copy()}><Copy aria-hidden="true" /> Copy link</Button>
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2 py-1 text-sm underline underline-offset-4">
            Open review <ExternalLink size={14} aria-hidden="true" />
          </a>
        </div>
      ) : link !== undefined && (
        <Button size="sm" disabled={busy} onClick={() => void act("create")}>
          {link ? "Create new review link" : "Create review link"}
        </Button>
      )}
      {link?.active && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("revoke")}>Revoke link</Button>
      )}
    </section>
  );
}
