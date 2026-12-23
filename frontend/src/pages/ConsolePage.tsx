// Module 1: the super admin console (users, workspaces, plans, blocked words, audit log, platform analytics).
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";
import { formatDate } from "../lib/format.js";
import type { Plan } from "../types";
import { AnalyticsPage, PlatformAnalytics } from "./AnalyticsPage";

type Tab = "home" | "users" | "workspaces" | "members" | "invites" | "uploads" | "plans" | "terms" | "audit" | "usage" | "analytics";
const TABS: { group: string; tabs: { k: Tab; label: string }[] }[] = [
  { group: "Overview", tabs: [{ k: "home", label: "Overview" }, { k: "analytics", label: "Platform analytics" }] },
  { group: "People", tabs: [{ k: "users", label: "Users" }, { k: "workspaces", label: "Workspaces" }, { k: "members", label: "Memberships" }, { k: "invites", label: "Invitations" }] },
  { group: "Content", tabs: [{ k: "uploads", label: "Uploads" }, { k: "terms", label: "Blocked words" }, { k: "plans", label: "Plans" }] },
  { group: "Records", tabs: [{ k: "audit", label: "Audit log" }, { k: "usage", label: "Usage events" }] },
];

export function ConsolePage({ openPage, openWorkspace }: { openPage: (p: "docs" | "eval") => void; openWorkspace: (id: string) => void }) {
  const [tab, setTab] = useState<Tab>("home");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try { await fn(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  return (
    <div className="page">
      <div className="page-head"><div><h1>Console</h1><p>For the StartupGauge team (super admin) only. History (audit log and usage events) is read only.</p></div></div>
      <div className="group-tabs" role="tablist">
        {TABS.map((g) => (
          <div key={g.group}><span className="muted small">{g.group}</span>
            <div>{g.tabs.map((x) => <button key={x.k} role="tab" aria-selected={tab === x.k} className={`tab ${tab === x.k ? "on" : ""}`} onClick={() => { setTab(x.k); setMsg(null); }}>{x.label}</button>)}</div></div>
        ))}
      </div>
      {msg && <div className={msg.ok ? "okbox" : "err"} style={{ marginBottom: 12 }}>{msg.text}</div>}
      {tab === "home" && <Home openPage={openPage} run={run} />}
      {tab === "users" && <Users run={run} />}
      {tab === "workspaces" && <Workspaces run={run} open={openWorkspace} />}
      {tab === "members" && <SearchList kind="memberships" />}
      {tab === "invites" && <SearchList kind="invitations" />}
      {tab === "uploads" && <SearchList kind="uploads" />}
      {tab === "plans" && <Plans run={run} />}
      {tab === "terms" && <Terms run={run} />}
      {tab === "audit" && <Audit />}
      {tab === "usage" && <UsageEvents />}
      {tab === "analytics" && <PlatformAnalytics />}
    </div>
  );
}

type Run = (fn: () => Promise<unknown>, ok: string) => Promise<void>;

function Home({ openPage, run }: { openPage: (p: "docs" | "eval") => void; run: Run }) {
  const [s, setS] = useState<Record<string, number> | null>(null);
  useEffect(() => { api.get<Record<string, number>>("/api/console/summary").then(setS).catch(() => setS({})); }, []);
  const tiles: [string, string][] = [["users", "Users"], ["workspaces", "Workspaces"], ["signups_this_week", "Sign-ups this week"],
    ["active_workspaces_this_month", "Active workspaces this month"], ["blocked_attempts_this_week", "Blocked attempts this week"],
    ["questions_this_month", "Questions this month"]];
  return (
    <>
      {!s ? <Spinner /> : <div className="metrics">{tiles.map(([k, l]) => <div key={k} className="metric"><div className="k">{l}</div><div className="v">{s[k] ?? 0}</div></div>)}</div>}
      <div className="grid g2" style={{ marginTop: 16 }}>
        <div className="card"><h3>Knowledge base</h3><p className="muted">The shared documents every answer comes from (Module 3). Add, replace or remove documents there.</p>
          <button className="btn ghost" onClick={() => openPage("docs")}><Icon name="docs" size={16} /> Open the knowledge base</button></div>
        <div className="card"><h3>Test set</h3><p className="muted">Runs the 60 test questions and saves retriever and generator scores on the Evaluation page.</p>
          <button className="btn" onClick={() => run(() => api.post("/api/eval/run", { limit: null, retrieval_only: false }), t("Test set started. See the Evaluation page for progress."))}>
            <Icon name="play" size={15} /> Run test set</button>{" "}
          <button className="btn ghost" onClick={() => openPage("eval")}>Open Evaluation</button></div>
      </div>
    </>
  );
}

interface UserRow { id: string; email: string; name: string; provider: string; role: string; is_active: boolean; email_verified: boolean; created_at: string; last_login: string; workspaces: number }

function Users({ run }: { run: Run }) {
  const [q, setQ] = useState("");
  const [active, setActive] = useState("");
  const [since, setSince] = useState("");
  const [rows, setRows] = useState<UserRow[] | null>(null);
  const load = useCallback(() => api.get<UserRow[]>(`/api/console/users?q=${encodeURIComponent(q)}&active=${active}&joined_from=${since}`).then(setRows), [q, active, since]);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 10 }}>
        <input placeholder="Search by email or name" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1 }} />
        <select value={active} onChange={(e) => setActive(e.target.value)} style={{ width: "auto" }}>
          <option value="">All accounts</option><option value="yes">Active</option><option value="no">Deactivated</option></select>
        <label style={{ margin: 0 }}>Joined from</label><input type="date" value={since} onChange={(e) => setSince(e.target.value)} style={{ width: "auto" }} />
      </div>
      {!rows ? <Spinner /> : <table><thead><tr><th>Email</th><th>Name</th><th>Sign-in</th><th>Joined</th><th>Workspaces</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td data-no-translate>{r.provider === "demo" ? "demo account" : r.email}</td><td data-no-translate>{r.name}</td><td>{r.provider}{r.role === "admin" ? " (super admin)" : ""}</td>
          <td>{formatDate(r.created_at)}</td><td>{r.workspaces}</td>
          <td>{r.is_active ? (r.email_verified ? "Active" : "Waiting for email") : "Deactivated"}</td>
          <td style={{ textAlign: "end" }}><button className="btn ghost sm" onClick={async () => { await run(() => api.put(`/api/console/users/${r.id}/active`, { active: !r.is_active }), r.is_active ? t("Account deactivated.") : t("Account activated.")); load(); }}>
            {r.is_active ? "Deactivate" : "Activate"}</button></td></tr>)}</tbody></table>}
    </div>
  );
}

interface WsRow { id: string; name: string; plan: string; created_at: string; is_active: boolean; members: number; open_invites: number; uploads: number; questions: number }

function Workspaces({ run, open }: { run: Run; open: (id: string) => void }) {
  const [plan, setPlan] = useState("");
  const [rows, setRows] = useState<WsRow[] | null>(null);
  const [view, setView] = useState<string | null>(null);
  const load = useCallback(() => api.get<WsRow[]>(`/api/console/workspaces?plan=${plan}`).then(setRows), [plan]);
  useEffect(() => { load(); }, [load]);
  if (view) return <><button className="btn ghost sm" onClick={() => setView(null)}>Back to workspaces</button><AnalyticsPage workspaceId={view} /></>;
  return (
    <>
    <NewOrganization run={run} done={load} />
    <div className="card">
      <div className="row" style={{ marginBottom: 10 }}><label style={{ margin: 0 }}>Plan</label>
        <select value={plan} onChange={(e) => setPlan(e.target.value)} style={{ width: "auto" }}>
          <option value="">All plans</option><option value="free">Free</option><option value="founder">Founder</option><option value="team">Team</option><option value="incubator">Incubator</option></select></div>
      {!rows ? <Spinner /> : <table><thead><tr><th>Name</th><th>Plan</th><th>Members</th><th>Questions this month</th><th>Files</th><th>Created</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>
          <td data-no-translate>{r.name}</td><td>{r.plan}</td><td>{r.members}{r.open_invites ? ` + ${r.open_invites}` : ""}</td><td>{r.questions}</td><td>{r.uploads}</td>
          <td>{formatDate(r.created_at)}</td><td>{r.is_active ? "Active" : "Deactivated"}</td>
          <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
            <button className="btn ghost sm" onClick={() => open(r.id)} title="View this workspace's profile, files and chat as super admin (read only)">Open (read only)</button>{" "}
            <button className="btn ghost sm" onClick={() => setView(r.id)}>Analytics</button>{" "}
            <button className="btn ghost sm" onClick={async () => { await run(() => api.post(`/api/console/workspaces/${r.id}/revoke-invites`), t("Open invites revoked.")); load(); }}>Revoke invites</button>{" "}
            <button className="btn ghost sm" onClick={async () => { await run(() => api.put(`/api/console/workspaces/${r.id}/active`, { active: !r.is_active }), r.is_active ? t("Workspace deactivated.") : t("Workspace activated.")); load(); }}>
              {r.is_active ? "Deactivate" : "Activate"}</button></td></tr>)}</tbody></table>}
    </div>
    </>
  );
}

// Sir's flow: the super admin creates the organization and invites its admin; the admin adds documents and the team.
function NewOrganization({ run, done }: { run: Run; done: () => void }) {
  const [name, setName] = useState("");
  const [plan, setPlan] = useState("team");
  const [email, setEmail] = useState("");
  const create = async () => {
    await run(() => api.post("/api/console/workspaces", { name, plan, admin_email: email }),
      t("Organization created. An invite was sent to {email}.", { email }));
    setName(""); setEmail(""); done();
  };
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <h3>Create an organization</h3>
      <p className="muted small">{t("The admin you invite adds the organization's documents and its team. Everyone in the team searches those documents; no other organization can.")}</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Organization name" style={{ flex: 2, minWidth: 180 }} />
        <select value={plan} onChange={(e) => setPlan(e.target.value)} style={{ width: "auto" }} aria-label="Plan">
          <option value="free">Free</option><option value="founder">Founder</option><option value="team">Team</option><option value="incubator">Incubator</option></select>
        <input type="email" value={email} maxLength={254} onChange={(e) => setEmail(e.target.value)} placeholder="Admin's email" style={{ flex: 2, minWidth: 200 }} />
        <button className="btn" disabled={!name.trim() || !email.includes("@")} onClick={create}><Icon name="plus" size={15} /> Create and invite admin</button>
      </div>
    </div>
  );
}

function Plans({ run }: { run: Run }) {
  const [plans, setPlans] = useState<Plan[] | null>(null);
  useEffect(() => { api.get<Plan[]>("/api/plans").then(setPlans); }, []);
  if (!plans) return <Spinner />;
  const set = (i: number, k: keyof Plan, v: string) => setPlans(plans.map((p, j) => (j === i ? { ...p, [k]: Number(v) } : p)));
  const fields: [keyof Plan, string][] = [["price_pkr", "Price (PKR, display only)"], ["max_members", "Members"],
    ["max_questions_per_month", "Questions a month"], ["max_uploads", "Uploads"], ["max_upload_mb", "Max file size (MB)"]];
  return (
    <div className="card">
      <p className="muted small">Limits are stored in the database, so they change here without touching code.</p>
      <table><thead><tr><th>Plan</th>{fields.map(([, l]) => <th key={l}>{l}</th>)}<th /></tr></thead>
        <tbody>{plans.map((p, i) => <tr key={p.key}><td><b>{p.name}</b></td>
          {fields.map(([k]) => <td key={k}><input type="number" min={0} value={p[k] as number} onChange={(e) => set(i, k, e.target.value)} style={{ width: 100 }} /></td>)}
          <td><button className="btn sm" onClick={() => run(() => api.put(`/api/console/plans/${p.key}`, {
            price_pkr: p.price_pkr, max_members: p.max_members, max_questions_per_month: p.max_questions_per_month,
            max_uploads: p.max_uploads, max_upload_mb: p.max_upload_mb }), t("{plan} plan saved.", { plan: p.name }))}>Save</button></td></tr>)}</tbody></table>
    </div>
  );
}

interface Term { id: number; term: string; language: string; is_active: boolean; created_at: string }

function Terms({ run }: { run: Run }) {
  const [rows, setRows] = useState<Term[] | null>(null);
  const [f, setF] = useState({ term: "", language: "en" });
  const load = useCallback(() => api.get<Term[]>("/api/console/blocked-terms").then(setRows), []);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="card" data-no-translate-terms>
      <p className="muted small">Whole words only: a normal word that happens to contain a blocked word is not refused. Changes apply within 5 minutes everywhere, at once on this server.</p>
      <div className="row" style={{ marginBottom: 12 }}>
        <input placeholder="Word or phrase" value={f.term} onChange={(e) => setF({ ...f, term: e.target.value })} style={{ flex: 1 }} dir="auto" />
        <select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} style={{ width: "auto" }}><option value="en">English</option><option value="ur">Urdu</option></select>
        <button className="btn" onClick={async () => { await run(() => api.post("/api/console/blocked-terms", f), t("Term added.")); setF({ ...f, term: "" }); load(); }}>Add</button>
      </div>
      {!rows ? <Spinner /> : <table><thead><tr><th>Term</th><th>Language</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td data-no-translate dir="auto">{r.term}</td><td>{r.language === "ur" ? "Urdu" : "English"}</td><td>{r.is_active ? "On" : "Off"}</td>
          <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
            <button className="btn ghost sm" onClick={async () => { await run(() => api.put(`/api/console/blocked-terms/${r.id}`, { active: !r.is_active }), t("Saved.")); load(); }}>{r.is_active ? "Switch off" : "Switch on"}</button>{" "}
            <button className="btn ghost sm" onClick={async () => { await run(() => api.del(`/api/console/blocked-terms/${r.id}`), t("Term removed.")); load(); }}><Icon name="trash" size={14} /></button></td></tr>)}</tbody></table>}
    </div>
  );
}

interface AuditRow { id: number; at: string; actor: string; action: string; target: string; workspace: string; detail: string }

function Audit() {
  const [action, setAction] = useState("");
  const [d, setD] = useState<{ actions: string[]; rows: AuditRow[] } | null>(null);
  useEffect(() => { api.get<{ actions: string[]; rows: AuditRow[] }>(`/api/console/audit?action=${action}`).then(setD); }, [action]);
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 10 }}><label style={{ margin: 0 }}>Action</label>
        <select value={action} onChange={(e) => setAction(e.target.value)} style={{ width: "auto" }}><option value="">All</option>
          {d?.actions.map((a) => <option key={a} value={a}>{a}</option>)}</select></div>
      {!d ? <Spinner /> : <table data-no-translate><thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Target</th><th>Workspace</th><th>Detail</th></tr></thead>
        <tbody>{d.rows.map((r) => <tr key={r.id}><td>{r.at.replace("T", " ")}</td><td><code>{r.actor}</code></td><td>{r.action}</td><td>{r.target}</td>
          <td><code>{r.workspace}</code></td><td className="small">{r.detail}</td></tr>)}</tbody></table>}
    </div>
  );
}

interface UsageRow { id: number; workspace_id: string; event_type: string; tokens: number | null; cost_pkr: number | null; seconds: number | null; created_at: string }

function UsageEvents() {
  const [rows, setRows] = useState<UsageRow[] | null>(null);
  useEffect(() => { api.get<UsageRow[]>("/api/console/usage").then(setRows); }, []);
  return (
    <div className="card">
      <p className="muted small">No names, emails or question text are stored here.</p>
      {!rows ? <Spinner /> : <table data-no-translate><thead><tr><th>When</th><th>Workspace</th><th>Event</th><th>Tokens</th><th>Cost (PKR)</th><th>Seconds</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{r.created_at.replace("T", " ")}</td><td><code>{r.workspace_id}</code></td><td>{r.event_type}</td>
          <td>{r.tokens ?? ""}</td><td>{r.cost_pkr ?? ""}</td><td>{r.seconds ?? ""}</td></tr>)}</tbody></table>}
    </div>
  );
}

const LISTS = {
  memberships: { cols: [["workspace", "Workspace"], ["email", "Email"], ["role", "Role"], ["joined_at", "Joined"]],
    filter: [["", "All roles"], ["admin", "Admin"], ["member", "Member"]], param: "role" },
  invitations: { cols: [["workspace", "Workspace"], ["email", "Email"], ["role", "Role"], ["sent", "Sent"], ["expires", "Expires"], ["status", "Status"]],
    filter: [["", "All"], ["open", "Open"], ["used", "Accepted"], ["revoked", "Revoked"], ["expired", "Expired"]], param: "status" },
  uploads: { cols: [["workspace", "Workspace"], ["name", "Name"], ["type", "Type"], ["size_bytes", "Size"], ["status", "Status"], ["created_at", "Date"]],
    filter: [["", "All"], ["stored", "Stored"], ["processing", "Processing"], ["ready", "Ready"], ["failed", "Failed"]], param: "status" },
} as const;

function SearchList({ kind }: { kind: keyof typeof LISTS }) {
  const L = LISTS[kind];
  const [q, setQ] = useState("");
  const [f, setF] = useState("");
  const [rows, setRows] = useState<Record<string, string | number>[] | null>(null);
  useEffect(() => { api.get<Record<string, string | number>[]>(`/api/console/${kind}?q=${encodeURIComponent(q)}&${L.param}=${f}`).then(setRows); }, [kind, q, f, L.param]);
  const show = (k: string, v: string | number) => (k.endsWith("_at") || k === "sent" || k === "expires") && v ? formatDate(String(v))
    : k === "size_bytes" ? `${Math.max(1, Math.round(Number(v) / 1024))} KB` : String(v ?? "");
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 10 }}>
        {kind !== "uploads" && <input placeholder="Search by email or workspace" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1 }} />}
        <select value={f} onChange={(e) => setF(e.target.value)} style={{ width: "auto" }}>{L.filter.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      </div>
      {!rows ? <Spinner /> : !rows.length ? <p className="muted">Nothing found.</p> : (
        <table><thead><tr>{L.cols.map(([, l]) => <th key={l}>{l}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{L.cols.map(([k]) => <td key={k} data-no-translate={k === "email" || k === "name" || k === "workspace" ? "" : undefined}>{show(k, r[k])}</td>)}</tr>)}</tbody></table>)}
    </div>
  );
}
