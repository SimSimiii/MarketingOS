"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { api, atLeast, type UserPlan, type UserSummary } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { PageHeader, Shell } from "@/components/shell";
import { Badge, Button, Card, Empty, Field, Notice, Select } from "@/components/ui";

const PAGE_SIZE = 25;

export default function UsersPage() {
  return (
    <Shell>
      <UsersBody />
    </Shell>
  );
}

function UsersBody() {
  const { admin: me } = useSession();
  const [search, setSearch] = useState("");
  const [plan, setPlan] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);

  const [rows, setRows] = useState<UserSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [checkedAt, setCheckedAt] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.listUsers({ search, plan, status, limit: PAGE_SIZE, offset });
      setRows(result.items);
      setTotal(result.total);
      setCheckedAt(Date.now());
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Could not load accounts.");
    } finally {
      setLoading(false);
    }
  }, [search, plan, status, offset]);

  // Debounced, because this fires on every keystroke in the search box and
  // each one is a query with three counts behind it.
  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  return (
    <>
      <PageHeader
        title="Accounts"
        description="Everyone with a login. Search matches email, name and company."
      />

      {atLeast(me?.role, "admin") && <>
        <BetaInviteForm onCreated={load} />
        <details className="mb-6">
          <summary className="mb-3 cursor-pointer text-sm text-muted">Create an account manually</summary>
          <NewTesterForm onCreated={load} />
        </details>
      </>}

      <div className="mb-4 grid gap-3 sm:grid-cols-[2fr_1fr_1fr]">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-muted">Search</span>
          <input
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setOffset(0);
            }}
            placeholder="email, name or company"
            className="w-full rounded-lg border border-line bg-bg px-3 py-2 text-sm placeholder:text-muted/60"
          />
        </label>
        <Select
          label="Plan"
          value={plan}
          onChange={(value) => {
            setPlan(value);
            setOffset(0);
          }}
        >
          <option value="">Any plan</option>
          <option value="free">Free</option>
          <option value="pro">Pro</option>
          <option value="business">Business</option>
        </Select>
        <Select
          label="Status"
          value={status}
          onChange={(value) => {
            setStatus(value);
            setOffset(0);
          }}
        >
          <option value="">Any status</option>
          <option value="active">Active</option>
          <option value="pending">Pending</option>
          <option value="suspended">Suspended</option>
        </Select>
      </div>

      <Notice>{error}</Notice>

      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full min-w-[54rem] text-sm">
          <thead>
            <tr className="border-b border-line text-left text-xs uppercase tracking-wider text-muted">
              <th className="px-4 py-3 font-medium">Account</th>
              <th className="px-4 py-3 font-medium">Plan</th>
              <th className="px-4 py-3 font-medium">Status</th>
              <th className="px-4 py-3 text-right font-medium">Brands</th>
              <th className="px-4 py-3 text-right font-medium">Campaigns</th>
              <th className="px-4 py-3 text-right font-medium">Runs</th>
              <th className="px-4 py-3 font-medium">Joined</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((user) => (
              <tr key={user.id} className="border-b border-line/60 last:border-0 hover:bg-white/3">
                <td className="px-4 py-3">
                  <Link href={`/users/${user.id}/`} className="font-medium text-violet-soft hover:underline">
                    {user.full_name ?? user.email}
                  </Link>
                  <p className="text-xs text-muted">
                    {user.email}
                    {user.company_name && ` · ${user.company_name}`}
                  </p>
                </td>
                <td className="px-4 py-3">
                  <Badge tone={user.plan === "free" ? "neutral" : "violet"}>{user.plan}</Badge>
                </td>
                <td className="px-4 py-3">
                  <Badge tone={user.status === "suspended" ? "danger" : "ok"}>{user.status}</Badge>
                  {user.beta_expires_at && <div className="mt-1 text-xs text-muted">
                    {Date.parse(user.beta_expires_at) <= checkedAt ? "Beta expired" : user.beta_accepted_at ? "Beta active" : "Invitation pending"}
                    <p>Ends {formatDateTime(user.beta_expires_at)}</p>
                  </div>}
                </td>
                <td className="px-4 py-3 text-right tabular-nums">{user.brands}</td>
                <td className="px-4 py-3 text-right tabular-nums">{user.campaigns}</td>
                <td className="px-4 py-3 text-right tabular-nums">
                  {user.beta_expires_at ? user.runs_used : user.runs}
                  {(user.beta_expires_at || user.monthly_run_quota > 0) && (
                    <span className="text-muted"> / {user.monthly_run_quota}{user.beta_expires_at ? " jobs" : ""}</span>
                  )}
                </td>
                <td className="px-4 py-3 text-muted">{formatDate(user.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && !loading && <Empty>No account matches that.</Empty>}
        {loading && rows.length === 0 && <Empty>Loading…</Empty>}
      </div>

      <div className="mt-4 flex items-center justify-between text-sm text-muted">
        <span>
          {total === 0
            ? "No accounts"
            : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} of ${total}`}
        </span>
        <div className="flex gap-2">
          <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </Button>
          <Button
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Next
          </Button>
        </div>
      </div>
    </>
  );
}

function BetaInviteForm({ onCreated }: { onCreated: () => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [limit, setLimit] = useState("8");
  const [days, setDays] = useState("14");
  const [origin, setOrigin] = useState("");
  const [created, setCreated] = useState<Awaited<ReturnType<typeof api.inviteBeta>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  let link = created?.invitation_url || "";
  if (created && !link && origin) {
    try {
      const base = new URL(origin.trim());
      if (["https:", "http:"].includes(base.protocol) && !base.username && !base.password && !base.search && !base.hash && base.pathname === "/") {
        link = new URL(created.invitation_path, base).href;
      }
    } catch { /* Wait for a complete origin. */ }
  }

  return (
    <Card title="Invite a private beta tester" className="mb-4">
      <p className="mb-4 text-sm text-muted">Create a named, single-use link. The tester chooses a password and goes directly to their first campaign.</p>
      <form className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-[1.4fr_1.7fr_0.8fr_0.8fr_auto]" onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        setError("");
        setCopied(false);
        setCreated(null);
        try {
          const result = await api.inviteBeta({ email, full_name: name, job_limit: Number(limit), expires_in_days: Number(days) });
          setCreated(result);
          setEmail("");
          setName("");
          await onCreated();
        } catch (failure) {
          setError(failure instanceof Error ? failure.message : "Could not create an invitation.");
        } finally { setBusy(false); }
      }}>
        <Field label="Tester name" required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} />
        <Field label="Email" type="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
        <Field label="Total jobs" type="number" min={1} max={10000} required value={limit} onChange={(event) => setLimit(event.target.value)} />
        <Field label="Access days" type="number" min={1} max={365} required value={days} onChange={(event) => setDays(event.target.value)} />
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Creating…" : "Create invitation"}</Button>
      </form>
      <p className="mt-2 text-xs text-muted">Reissuing an unused invitation for the same email replaces its previous link. Jobs and expiry apply to the entire beta.</p>
      {error && <div className="mt-3"><Notice>{error}</Notice></div>}
      {created && <section className="mt-4 space-y-3 rounded-lg border border-line p-4">
        <p className="font-medium text-sm">Invitation ready for {created.user.email}</p>
        <p className="text-xs text-muted">{created.user.monthly_run_quota} total jobs · Ends {formatDateTime(created.user.beta_expires_at)}. Copy this link now and send it directly to the named tester.</p>
        {!created.invitation_url && <Field label="MarketingOS app origin" type="url" placeholder="https://app.example.com" value={origin} onChange={(event) => { setOrigin(event.target.value); setCopied(false); }} hint="The customer app's URL, where the tester will open the invitation." />}
        {link && <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-0 flex-1 basis-64"><Field label="Invitation link" value={link} readOnly onFocus={(event) => event.target.select()} /></div>
          <Button type="button" onClick={async () => {
            try { await navigator.clipboard.writeText(link); setCopied(true); }
            catch { setError("Select the invitation link to copy it manually."); }
          }}>{copied ? "Copied" : "Copy link"}</Button>
        </div>}
      </section>}
    </Card>
  );
}

/** Public signup is off, so this is how a tester gets in. Leave the password
 *  blank and one is generated and shown here once - it is not stored anywhere
 *  this console can read it back from. */
function NewTesterForm({ onCreated }: { onCreated: () => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [plan, setPlan] = useState<UserPlan>("free");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<{ email: string; password: string | null } | null>(null);

  return (
    <div className="mb-6">
      <Card title="Create a test account">
        <form
          className="grid gap-3 sm:grid-cols-[2fr_1.5fr_1fr_1.5fr_auto] sm:items-end"
          onSubmit={async (event) => {
            event.preventDefault();
            setBusy(true);
            setError("");
            setCreated(null);
            try {
              const result = await api.createUser({
                email,
                plan,
                full_name: name || undefined,
                password: password || undefined,
              });
              setCreated({ email: result.user.email, password: result.generated_password });
              setEmail("");
              setName("");
              setPassword("");
              await onCreated();
            } catch (exception) {
              setError(exception instanceof Error ? exception.message : "Could not create it.");
            } finally {
              setBusy(false);
            }
          }}
        >
          <Field
            label="Email"
            type="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <Field label="Name" value={name} onChange={(event) => setName(event.target.value)} />
          <Select label="Plan" value={plan} onChange={(value) => setPlan(value as UserPlan)}>
            <option value="free">Free</option>
            <option value="pro">Pro</option>
            <option value="business">Business</option>
          </Select>
          <Field
            label="Password"
            type="text"
            minLength={10}
            autoComplete="off"
            placeholder="blank = generate one"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Creating…" : "Create"}
          </Button>
        </form>
        <div className="mt-3 space-y-2">
          <Notice>{error}</Notice>
          {created && (
            <Notice tone="ok">
              {created.password
                ? `${created.email} can sign in with ${created.password} - copy it now, it is not shown again.`
                : `${created.email} can sign in with the password you chose.`}
            </Notice>
          )}
        </div>
      </Card>
    </div>
  );
}
