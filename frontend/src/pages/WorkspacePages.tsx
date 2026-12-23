// Module 1: create a workspace, plans, team (members and invites), workspace settings, and the usage bar.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { User } from "../auth";
import { Icon, Spinner } from "../components/ui";
import { getLang, t } from "../lib/i18n";
import { formatDate } from "../lib/format.js";
import type { Plan, Usage, WorkspaceInfo } from "../types";

const pkr = (n: number) => (n ? `PKR ${n.toLocaleString("en-PK")}` : t("Free"));

function Msg({ m }: { m: { ok: boolean; text: string } | null }) {
  return m ? <div className={m.ok ? "okbox" : "err"} style={{ marginTop: 12 }}>{m.text}</div> : null;
}

export function PlanCards({ current, onPick, busy }: { current?: string; onPick: (k: string) => void; busy?: boolean }) {
  const [plans, setPlans] = useState<Plan[]>([]);
  useEffect(() => { api.get<Plan[]>("/api/plans").then(setPlans).catch(() => setPlans([])); }, []);
  if (!plans.length) return <Spinner />;
  return (
    <div className="plan-grid">
      {plans.map((p) => (
        <div key={p.key} className={`card plan ${current === p.key ? "on" : ""}`}>
          <h3>{p.name}</h3>
          <div className="price">{pkr(p.price_pkr)}{p.price_pkr ? <span className="muted small"> {t("a month")}</span> : null}</div>
          <p className="muted small">{p.note}</p>
          <ul>
            <li>{t(p.max_members === 1 ? "1 member" : "{n} members", { n: p.max_members })}</li>
            <li>{t("{n} questions a month", { n: p.max_questions_per_month.toLocaleString("en-GB") })}</li>
            <li>{t("{n} uploaded files", { n: p.max_uploads })}</li>
            <li>{t("Files up to {n} MB", { n: p.max_upload_mb })}</li>
          </ul>
          <button className={`btn block ${current === p.key ? "ghost" : ""}`} disabled={busy || current === p.key} onClick={() => onPick(p.key)}>
            {current === p.key ? "Current plan" : "Choose plan"}
          </button>
        </div>
      ))}
    </div>
  );
}

export function CreateWorkspacePage({ user, onCreated }: { user: User; onCreated: () => void }) {
  const [name, setName] = useState(user.organisation ?? "");
  const [plan, setPlan] = useState("free");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const create = async () => {
    if (name.trim().length < 2) { setErr(t("Enter your startup's name.")); return; }
    setBusy(true); setErr("");
    try { await api.post("/api/workspaces", { name, plan }); onCreated(); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className="wizard-wrap">
      <div className="wizard" style={{ maxWidth: 940 }}>
        <div className="card" style={{ padding: 26 }}>
          <h1>Create your workspace</h1>
          <p className="muted">A workspace is one startup. You become its admin and can invite your team. Everything you save stays inside it.</p>
          <div className="field" style={{ maxWidth: 420 }}><label>Startup name</label>
            <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="For example Alpha Labs" autoFocus /></div>
          <h3 style={{ marginTop: 18 }}>Pick a plan</h3>
          <p className="muted small">Demo mode: no payment taken. You can change the plan later.</p>
          <PlanCards current={plan} onPick={setPlan} />
          {err && <div className="err" style={{ marginTop: 14 }}>{err}</div>}
          <div className="wizard-foot"><span /><button className="btn" disabled={busy} onClick={create}>{busy ? "Please wait" : "Create workspace"}</button></div>
        </div>
      </div>
    </div>
  );
}

export function UsageBar({ usage, compact }: { usage: Usage; compact?: boolean }) {
  const q = usage.questions_used, ql = usage.plan.max_questions_per_month;
  const m = usage.members, ml = usage.plan.max_members;
  const pct = (a: number, b: number) => Math.min(100, b ? (a / b) * 100 : 100);
  return (
    <div className={`card usage ${compact ? "compact" : ""}`}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <b>{t("{plan} plan", { plan: t(usage.plan.name) })}</b>
        <span className="muted small">{t("Questions reset on {date}", { date: new Date(`${usage.resets_on}T00:00:00`).toLocaleDateString(getLang() === "ur" ? "ur-PK" : "en-GB", { day: "numeric", month: "long", year: "numeric" }) })}</span>
      </div>
      <div className="usage-row"><span>{t("Questions this month: {a} of {b}", { a: q, b: ql })}</span>
        <div className="bar"><i style={{ width: `${pct(q, ql)}%`, background: q >= ql ? "var(--red)" : undefined }} /></div></div>
      <div className="usage-row"><span>{t("Members: {a} of {b}", { a: m, b: ml })}</span>
        <div className="bar"><i style={{ width: `${pct(m, ml)}%` }} /></div></div>
      {!compact && <div className="usage-row"><span>{t("Uploaded files: {a} of {b}", { a: usage.uploads, b: usage.plan.max_uploads })}</span>
        <div className="bar"><i style={{ width: `${pct(usage.uploads, usage.plan.max_uploads)}%` }} /></div></div>}
    </div>
  );
}

export function useWorkspace() {
  const [ws, setWs] = useState<(WorkspaceInfo & { usage: Usage }) | null>(null);
  const load = useCallback(() => api.get<WorkspaceInfo & { usage: Usage }>("/api/workspace").then(setWs).catch(() => setWs(null)), []);
  useEffect(() => { load(); }, [load]);
  return { ws, reload: load };
}

export function PlansPage({ onChanged }: { onChanged: () => void }) {
  const { ws, reload } = useWorkspace();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const pick = async (plan: string) => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.put<{ note: string }>("/api/workspace/plan", { plan });
      setMsg({ ok: true, text: r.note || t("Plan changed.") }); reload(); onChanged();
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    finally { setBusy(false); }
  };
  if (!ws) return <div className="page"><Spinner /></div>;
  const admin = ws.role === "admin" || ws.role === "super";
  return (
    <div className="page">
      <div className="page-head"><div><h1>Plans and usage</h1><p>Prices are for display only. Choosing a paid plan shows "Demo mode: no payment taken" and switches the plan.</p></div></div>
      <UsageBar usage={ws.usage} />
      <div style={{ height: 16 }} />
      {admin ? <PlanCards current={ws.plan} onPick={pick} busy={busy} /> : <p className="muted">Only a workspace admin can change the plan.</p>}
      <Msg m={msg} />
    </div>
  );
}

interface Member { user_id: string; name: string; email: string; role: string; joined_at: string; me: boolean }
interface Invite { id: number; email: string; role: string; sent: string; expires: string; status: string }

export function TeamPage({ user, onChanged }: { user: User; onChanged: () => void }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [denied, setDenied] = useState("");
  const [f, setF] = useState({ email: "", role: "member" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => {
    api.get<Member[]>("/api/workspace/members").then(setMembers).catch((e) => setDenied((e as Error).message));
    api.get<Invite[]>("/api/workspace/invites").then(setInvites).catch(() => setInvites([]));
  }, []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try { await fn(); setMsg({ ok: true, text: ok }); load(); onChanged(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const leave = () => run(() => api.post("/api/workspace/leave"), t("You left the workspace."));
  if (denied) return (
    <div className="page"><div className="page-head"><div><h1>Team</h1></div></div>
      <div className="err">{denied}</div>
      {user.workspace?.role === "member" && <button className="btn ghost" style={{ marginTop: 14 }} onClick={leave}>Leave this workspace</button>}
      <Msg m={msg} /></div>
  );
  if (!members) return <div className="page"><Spinner /></div>;
  const open = invites.filter((i) => i.status === "open");
  return (
    <div className="page">
      <div className="page-head"><div><h1>Team</h1><p>Members of this workspace, their role, and open invites. Admins manage the team; members use the workspace.</p></div></div>
      <div className="card">
        <table>
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Joined</th><th /></tr></thead>
          <tbody>{members.map((m) => (
            <tr key={m.user_id}>
              <td>{m.name}{m.me && <span className="muted small"> ({t("you")})</span>}</td><td data-no-translate>{m.email}</td>
              <td><select value={m.role} onChange={(e) => run(() => api.put(`/api/workspace/members/${m.user_id}/role`, { role: e.target.value }), t("Role changed."))} style={{ width: "auto" }}>
                <option value="admin">Admin</option><option value="member">Member</option></select></td>
              <td>{formatDate(m.joined_at)}</td>
              <td style={{ textAlign: "end" }}>{m.me
                ? <button className="btn ghost sm" onClick={leave}>Leave</button>
                : <button className="btn ghost sm" onClick={() => run(() => api.del(`/api/workspace/members/${m.user_id}`), t("Member removed."))}>Remove</button>}</td>
            </tr>))}</tbody>
        </table>
      </div>
      <h2 style={{ marginTop: 24 }}>Invite a teammate</h2>
      <div className="card">
        <div className="row">
          <input type="email" placeholder="teammate@example.com" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} style={{ flex: 1, minWidth: 220 }} />
          <select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} style={{ width: "auto" }}>
            <option value="member">Member</option><option value="admin">Admin</option></select>
          <button className="btn" onClick={() => run(async () => { await api.post("/api/workspace/invites", f); setF({ ...f, email: "" }); }, t("Invite sent. The link works once and expires in 7 days."))}>Send invite</button>
        </div>
        <p className="muted small" style={{ marginBottom: 0 }}>At most 20 invites a day. Your plan's member limit counts open invites too.</p>
      </div>
      <Msg m={msg} />
      <h2 style={{ marginTop: 24 }}>Invites</h2>
      <div className="card">
        {!invites.length ? <p className="muted">No invites yet.</p> : (
          <table>
            <thead><tr><th>Email</th><th>Role</th><th>Sent</th><th>Expires</th><th>Status</th><th /></tr></thead>
            <tbody>{invites.map((i) => (
              <tr key={i.id}>
                <td data-no-translate>{i.email}</td><td>{i.role === "admin" ? "Admin" : "Member"}</td><td>{formatDate(i.sent)}</td>
                <td>{formatDate(i.expires)}</td><td><span className={`chip st-${i.status}`}>{statusLabel(i.status)}</span></td>
                <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>{i.status === "open" && <>
                  <button className="btn ghost sm" onClick={() => run(() => api.post(`/api/workspace/invites/${i.id}/resend`), t("Invite sent again with a new link."))}>Resend</button>{" "}
                  <button className="btn ghost sm" onClick={() => run(() => api.del(`/api/workspace/invites/${i.id}`), t("Invite revoked."))}>Revoke</button></>}</td>
              </tr>))}</tbody>
          </table>)}
        {open.length > 0 && <p className="muted small">{t("{n} open", { n: open.length })}</p>}
      </div>
    </div>
  );
}

function statusLabel(s: string) {
  return ({ open: "Open", used: "Accepted", revoked: "Revoked", expired: "Expired" } as Record<string, string>)[s] ?? s;
}

export function WorkspaceSettingsPage({ onChanged, onDeleted }: { onChanged: () => void; onDeleted: () => void }) {
  const { ws, reload } = useWorkspace();
  const [name, setName] = useState("");
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (ws) setName(ws.name); }, [ws]);
  if (!ws) return <div className="page"><Spinner /></div>;
  if (ws.role === "member") return <div className="page"><h1>Workspace settings</h1><div className="err">Permission denied. Only a workspace admin can do this.</div></div>;
  const run = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setMsg(null);
    try { await fn(); setMsg({ ok: true, text: ok }); reload(); onChanged(); after?.(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  return (
    <div className="page" style={{ maxWidth: 760 }}>
      <div className="page-head"><div><h1>Workspace settings</h1><p>Only admins see this page.</p></div></div>
      <div className="card">
        <h3>Rename</h3>
        <div className="row"><input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} style={{ flex: 1 }} />
          <button className="btn" onClick={() => run(() => api.put("/api/workspace", { name }), t("Workspace renamed."))}>Save</button></div>
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        <h3>Organization documents</h3>
        <p className="muted small">{t("Every file in Files is searched for every member's questions. Choose who may add files.")}</p>
        <label className="row" style={{ gap: 8, margin: 0, cursor: "pointer" }}>
          <input type="checkbox" style={{ width: "auto" }} checked={ws.members_can_upload !== false}
            onChange={(e) => run(() => api.put("/api/workspace/settings", { members_can_upload: e.target.checked }),
              e.target.checked ? t("Members can now add documents.") : t("Only admins can add documents now."))} />
          {t("Members can add documents (otherwise only admins)")}
        </label>
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        <h3>Plan</h3>
        <p>{t("Current plan: {plan}", { plan: t(ws.usage.plan.name) })}</p>
        <p className="muted small">Change the plan on the Plans and usage page.</p>
      </div>
      <div className="card" style={{ marginTop: 14, borderColor: "var(--err-line)" }}>
        <h3 style={{ color: "var(--red)" }}>Delete workspace</h3>
        <p className="muted">This deletes the workspace, its startup profile, checklist, invites and uploaded files for every member. It cannot be undone.</p>
        <label>{t("Type the workspace name to confirm:")} <b dir="auto">{ws.name}</b></label>
        <div className="row"><input value={confirm} onChange={(e) => setConfirm(e.target.value)} style={{ flex: 1 }} />
          <button className="btn red" disabled={confirm !== ws.name} onClick={() => run(() => api.del("/api/workspace", { confirm_name: confirm }), t("Workspace deleted."), onDeleted)}>
            <Icon name="trash" size={15} /> Delete workspace</button></div>
      </div>
      <Msg m={msg} />
    </div>
  );
}
