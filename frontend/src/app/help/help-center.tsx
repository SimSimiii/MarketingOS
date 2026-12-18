"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, LifeBuoy } from "lucide-react";

import { AuthWordmark } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, readAccessToken } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { API_URL } from "@/lib/config";
import { formatAbsolute } from "@/lib/format";
import type { Account } from "@/lib/types";

type Ticket = ApiSchemas["SupportRequestRead"];
type Category = ApiSchemas["SupportRequestCreate"]["category"];
const CATEGORIES: Record<Category, string> = {
  problem: "Something went wrong", access: "Access or job allowance", data: "My data or privacy",
  deletion: "Request data deletion", question: "Other question or feedback",
};

async function submitVerified(data: ApiSchemas["VerifiedSupportRequestCreate"]): Promise<Ticket> {
  const response = await fetch(`${API_URL}/auth/support-requests/verified`, {
    method: "POST", credentials: "omit", cache: "no-store",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === "string" ? body.detail : "Could not save your request. Please check your entries and try again.");
  return body as Ticket;
}

export function HelpCenter() {
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState<Category>("problem");
  const [message, setMessage] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [historyError, setHistoryError] = useState(false);
  const [history, setHistory] = useState<Ticket[]>([]);
  const [receipt, setReceipt] = useState<Ticket | null>(null);
  const requestId = useRef<string | null>(null);
  const submitting = useRef(false);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        if (!readAccessToken()) return;
        const user = await api.getCurrentUser();
        if (!active) return;
        setAccount(user);
        setEmail(user.email);
        try {
          const tickets = await api.listSupportRequests();
          if (active) setHistory(tickets);
        } catch { if (active) setHistoryError(true); }
      } catch { /* The password form remains usable when access has ended. */ }
      finally { if (active) setLoading(false); }
    }
    void load();
    return () => { active = false; };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current || !message.trim()) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    setReceipt(null);
    try {
      requestId.current ??= crypto.randomUUID();
      const data = { id: requestId.current, category, message: message.trim() };
      const saved = account ? await api.submitSupportRequest(data) : await submitVerified({ ...data, email, password });
      setReceipt(saved);
      setHistory((previous) => [saved, ...previous.filter((row) => row.id !== saved.id)]);
      setMessage("");
      setPassword("");
      requestId.current = null;
    } catch (failure) {
      if (account && failure instanceof ApiError && [401, 403].includes(failure.status)) {
        setAccount(null);
        setHistory([]);
        setError("Verify your account below to send this request even if your access has ended.");
      } else {
        setError(failure instanceof Error ? failure.message : "Could not submit your request. Try again.");
      }
    } finally { submitting.current = false; setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-[72rem] px-5 py-8 sm:px-8 sm:py-12">
      <header className="mb-9 flex flex-wrap items-center justify-between gap-4">
        <AuthWordmark />
        <Link href={account ? "/" : "/login/"} className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" aria-hidden="true" />{account ? "Back to workspace" : "Sign in"}</Link>
      </header>
      <h1 className="font-display text-4xl sm:text-5xl">Help & support</h1>
      <p className="mt-3 max-w-2xl text-sm leading-relaxed text-muted-foreground sm:text-base">Get help with your test, report a blocker or ask about your data and access.</p>
      <div className="mt-7 grid items-start gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <section id="report" className="scroll-mt-6 rounded-2xl border bg-card p-5 sm:p-7">
          <h2 className="flex items-center gap-2 text-lg font-semibold"><LifeBuoy className="size-5 text-violet-300" aria-hidden="true" /> Contact support</h2>
          <p className="mt-2 text-sm text-muted-foreground">Your request goes to the MarketingOS team. They can follow up using your account email. Support requests use no jobs.</p>
          {receipt && <div role="status" className="mt-4 rounded-xl border border-emerald-400/25 bg-emerald-400/5 p-3 text-sm text-emerald-200"><p className="flex items-center gap-2 font-semibold"><CheckCircle2 className="size-4" aria-hidden="true" /> Request received</p><p className="mt-1 break-all text-xs">Reference {receipt.id}</p></div>}
          <form onSubmit={submit} className="mt-5 space-y-4">
            <div className="space-y-2">
              <Label htmlFor="support-topic">What can we help with?</Label>
              <select id="support-topic" className="h-10 w-full rounded-lg border bg-background px-3 text-sm" value={category} disabled={busy} onChange={(event) => { setCategory(event.target.value as Category); requestId.current = null; }}>
                {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="support-message">{category === "deletion" ? "What would you like removed?" : "Tell us what happened"}</Label>
              <Textarea id="support-message" className="min-h-32" required maxLength={4000} value={message} disabled={busy} onChange={(event) => { setMessage(event.target.value); requestId.current = null; }} placeholder={category === "deletion" ? "A brand, specific content, or my entire workspace and account…" : "Which step were you on? What happened? What did you expect?"} />
              <p className="text-xs text-muted-foreground">Include relevant steps or a campaign reference. Keep passwords, private keys and recipient lists out of the message.</p>
            </div>
            {category === "deletion" && <p className="rounded-lg border border-amber-400/20 bg-amber-400/5 p-3 text-xs text-amber-100">The team will review your request and contact you to confirm the scope before removing data. Save any work you need first.</p>}
            {!loading && (account ? <p className="break-all text-xs text-muted-foreground">Submitting as {account.email}</p> : (
              <div className="space-y-3 rounded-xl border p-4">
                <p className="text-sm font-medium">Verify your account</p>
                <p className="text-xs text-muted-foreground">Use your existing account details, including after beta access expires. This verification only submits the support request.</p>
                <div className="space-y-1.5"><Label htmlFor="support-email">Account email</Label><Input id="support-email" autoComplete="username" type="email" required maxLength={320} disabled={busy} value={email} onChange={(event) => { setEmail(event.target.value); requestId.current = null; }} /></div>
                <div className="space-y-1.5"><Label htmlFor="support-password">Account password</Label><Input id="support-password" autoComplete="current-password" type="password" required maxLength={4096} disabled={busy} value={password} onChange={(event) => setPassword(event.target.value)} /></div>
                <p className="text-xs text-muted-foreground">If you cannot verify your account, the form is unavailable or you have yet to accept an invitation, reply to the person who invited you.</p>
              </div>
            ))}
            {error && <p role="alert" className="rounded-lg border border-amber-400/25 bg-amber-400/5 p-3 text-sm text-amber-200">{error}</p>}
            <Button className="w-full sm:w-auto" type="submit" disabled={loading || busy || !message.trim()}>{busy ? "Sending…" : "Send support request"}</Button>
          </form>
          {account && <div className="mt-7 border-t pt-5"><h3 className="text-sm font-semibold">Your recent requests</h3>
            {historyError && <p className="mt-2 text-xs text-muted-foreground">Some requests could not be loaded. Refresh this page to try again.</p>}
            {!historyError && !history.length && <p className="mt-2 text-xs text-muted-foreground">No requests yet.</p>}
            <ul className="mt-3 space-y-3">{history.map((ticket) => <li key={ticket.id} className="rounded-lg border p-3 text-sm"><div className="flex items-center justify-between gap-3"><span className="font-medium">{CATEGORIES[ticket.category]}</span><span className="text-xs text-violet-300">{ticket.status === "resolved" ? "Resolved" : "Open"}</span></div><p className="mt-2 whitespace-pre-wrap break-words text-muted-foreground">{ticket.message}</p><p className="mt-2 text-xs text-muted-foreground">{formatAbsolute(ticket.created_at)}</p></li>)}</ul>
          </div>}
        </section>
        <aside className="space-y-4 text-sm leading-relaxed text-muted-foreground">
          <section id="access" className="scroll-mt-6 rounded-2xl border bg-card p-5 sm:p-6">
            <h2 className="mb-3 text-lg font-semibold text-foreground">Private beta access</h2>
            {account?.beta_expires_at && <p className="mb-3 rounded-lg bg-violet-400/10 p-3 text-violet-100">{Math.max(0, account.monthly_run_quota - account.runs_used)} of {account.monthly_run_quota} jobs remaining. Access ends {formatAbsolute(account.beta_expires_at)} (local time).</p>}
            <ul className="list-disc space-y-2 pl-4"><li>Invitations are personal, time-limited and include a fixed total job allowance. Accepting a beta invitation requires no payment or paid subscription.</li><li>Preparation, research, generation and adjustments use jobs. Continuing admitted work reuses its allowance. Request an extension or additional jobs from support.</li><li>When access expires or is suspended, you cannot use the workspace. Save your exports before expiry. Expiration does not automatically erase stored work.</li><li>Review generated emails before using them. MarketingOS provides drafts and exports for your sending tool. Feedback about your first email and interest in a paid offer are optional.</li></ul>
          </section>
          <section id="data" className="scroll-mt-6 rounded-2xl border bg-card p-5 sm:p-6">
            <h2 className="mb-3 text-lg font-semibold text-foreground">How your data is used</h2>
            <ul className="list-disc space-y-2 pl-4"><li>We store account and session details (including device and IP information when available), websites and materials you add, campaign inputs, research, generated emails and their revisions to provide your workspace.</li><li>Relevant source material and prompts are processed by configured AI providers, such as OpenAI and Anthropic, to research, write and review your email. Research may query public websites and external search services.</li><li>The team can see beta progress, job usage, copy and download activity, and responses you voluntarily submit, including support requests, to operate and improve the pilot. Support requests go to the team without an AI model call.</li><li>Use material you are authorised to share. Avoid confidential customer records, credentials and recipient lists. Ask support about specific stored data, provider processing or retention.</li></ul>
          </section>
          <section id="deletion" className="scroll-mt-6 rounded-2xl border bg-card p-5 sm:p-6">
            <h2 className="mb-3 text-lg font-semibold text-foreground">Remove your data</h2>
            <p>You can remove individual campaigns and uploaded sources using their delete actions when available. Delete dependent content first if required. Save copies of anything you need.</p>
            <p className="mt-3">For full workspace removal, personal data or account closure, submit a deletion request. Specify what you want erased. Account closure alone leaves saved workspace records in storage. The team must handle full erasure separately.</p>
            <p className="mt-3">Copies you exported remain with you. Backups and operational or financial records may be retained separately. Ask the team what can be removed and when.</p>
            <a href="#report" onClick={() => { setCategory("deletion"); requestId.current = null; }} className="mt-4 inline-block text-violet-300 underline underline-offset-4">Request deletion</a>
          </section>
        </aside>
      </div>
    </div>
  );
}
