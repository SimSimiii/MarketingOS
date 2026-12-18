"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";

import { AuthWordmark } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { ApiSchemas } from "@/lib/api-schema";
import { API_URL } from "@/lib/config";
import { formatAbsolute } from "@/lib/format";

async function invitationRequest<T>(path: string, data: object): Promise<T> {
  const response = await fetch(`${API_URL}/auth/invitation${path}`, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof body?.detail === "string" ? body.detail : body?.detail?.[0]?.msg;
    throw new Error(message || "Could not open this invitation. Try again.");
  }
  return body as T;
}

export function InvitationForm() {
  const [token, setToken] = useState("");
  const [invitation, setInvitation] = useState<ApiSchemas["InvitationRead"] | null>(null);
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      const value = window.location.hash.slice(1);
      if (!/^[A-Za-z0-9_-]{64}$/.test(value)) {
        setLoading(false);
        setError("Open the complete invitation link from the person who invited you.");
        return;
      }
      setToken(value);
      invitationRequest<ApiSchemas["InvitationRead"]>("", { token: value })
        .then((result) => { if (active) setInvitation(result); })
        .catch((failure) => { if (active) setError(failure instanceof Error ? failure.message : "Could not load the invitation."); })
        .finally(() => { if (active) setLoading(false); });
    }, 0);
    return () => { active = false; clearTimeout(timer); };
  }, []);

  async function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!invitation || busy) return;
    setBusy(true);
    setError("");
    try {
      await invitationRequest("/accept", { token, password });
      window.location.replace("/onboarding/");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not accept the invitation.");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-[35rem] flex-col justify-center px-5 py-10 sm:px-8">
      <div className="mb-6"><AuthWordmark /></div>
      <section className="studio-hero rounded-3xl border p-6 sm:p-9">
        <p className="mb-2 text-sm font-medium text-violet-300">Private beta</p>
        <h1 className="font-display text-4xl leading-tight [overflow-wrap:anywhere]">{invitation?.full_name ? `Welcome, ${invitation.full_name}` : "Your invitation"}</h1>
        {loading && <p role="status" className="mt-4 text-muted-foreground">Checking your invitation…</p>}
        {invitation && (
          <>
            <p className="mt-3 text-sm text-muted-foreground">Your access is reserved for <strong className="break-all text-foreground">{invitation.email}</strong>. Choose your password to start with your business website.</p>
            <dl className="mt-5 grid gap-3 rounded-xl border bg-black/15 p-4 text-sm sm:grid-cols-2">
              <div><dt className="text-xs text-muted-foreground">Total job allowance</dt><dd className="mt-1 text-lg font-semibold">{invitation.job_limit} jobs</dd></div>
              <div><dt className="text-xs text-muted-foreground">Access ends (local time)</dt><dd className="mt-1 font-medium">{formatAbsolute(invitation.expires_at)}</dd></div>
            </dl>
            <p className="mt-3 text-xs text-muted-foreground">Research, generating an email and requesting adjustments use jobs. Your allowance covers the entire beta period.</p>
            <p className="mt-3 text-xs text-muted-foreground">Before accepting, see the <Link href="/help/#access" className="text-violet-300 underline underline-offset-4">beta access conditions and data information</Link>.</p>
            <form onSubmit={accept} className="mt-6 space-y-4">
              <div className="space-y-2">
                <Label htmlFor="invitation-password">Create your password</Label>
                <Input id="invitation-password" type="password" autoComplete="new-password" required minLength={10} maxLength={4096}
                  value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy} />
                <p className="text-xs text-muted-foreground">At least 10 characters.</p>
              </div>
              <Button type="submit" size="lg" className="w-full" disabled={busy || password.length < 10}>
                {busy ? "Activating access…" : "Accept invitation and get started"} <ArrowRight aria-hidden="true" />
              </Button>
            </form>
          </>
        )}
        {error && <p role="alert" className="mt-4 break-words rounded-lg border border-amber-400/25 bg-amber-400/5 p-3 text-sm text-amber-200">{error}</p>}
        <Link href="/login/?next=%2Fonboarding%2F" className="mt-4 inline-block text-sm text-violet-300 underline underline-offset-4">Already accepted? Sign in</Link>
        <Link href="/help/" className="mt-3 block text-sm text-violet-300 underline underline-offset-4">Need help with your invitation?</Link>
      </section>
    </div>
  );
}
