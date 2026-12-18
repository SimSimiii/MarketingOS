"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, readAccessToken } from "@/lib/api-client";
import { formatAbsolute } from "@/lib/format";
import { startVisiblePolling } from "@/lib/visible-polling";
import type { Account } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Use the actual admission counter, including jobs started outside this page. */
export function BetaAccessNotice({ className }: { className?: string }) {
  const [account, setAccount] = useState<Account | null>(null);
  const [stale, setStale] = useState(false);
  const [checkedAt, setCheckedAt] = useState(0);

  useEffect(() => {
    if (!readAccessToken()) return;
    let active = true;
    let stop: (() => void) | undefined;
    async function refresh() {
      try {
        const user = await api.getCurrentUser();
        if (!active) return;
        setAccount(user);
        setCheckedAt(Date.now());
        setStale(false);
        if (user.beta_expires_at && !stop) stop = startVisiblePolling(refresh, 15000);
      } catch {
        if (active) { setCheckedAt(Date.now()); setStale(true); }
      }
    }
    void refresh();
    return () => { active = false; stop?.(); };
  }, []);

  if (!account?.beta_expires_at) return null;
  const remaining = Math.max(0, account.monthly_run_quota - account.runs_used);
  const expired = Date.parse(account.beta_expires_at) <= checkedAt;
  return (
    <section aria-label="Private beta allowance" className={cn("rounded-xl border border-violet-400/25 bg-violet-400/5 p-3.5 text-sm", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="font-medium text-violet-100">Private beta{expired ? " · Access expired" : ""}</p>
        <p className="font-semibold tabular-nums">{remaining} of {account.monthly_run_quota} jobs remaining</p>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">Access ends {formatAbsolute(account.beta_expires_at)} (local time). This is your total allowance for the beta.</p>
      <p className="mt-1 text-xs text-muted-foreground">Research, email generation and adjustments use jobs. Continuing admitted work reuses its allowance.</p>
      {(expired || remaining === 0) && <p className="mt-2 text-xs text-amber-200">Contact the person who invited you {expired ? "to extend access" : "for additional jobs"}.</p>}
      <Link href="/help/" className="mt-2 inline-block text-xs text-violet-300 underline underline-offset-4">Get help or report a problem</Link>
      {stale && !expired && <p className="mt-1 text-xs text-muted-foreground">Showing the last available allowance.</p>}
    </section>
  );
}
