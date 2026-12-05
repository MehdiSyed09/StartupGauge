// Module 1: workspace analytics (workspace admins) and platform analytics (super admin, on the console).
import { useEffect, useState } from "react";
import { api } from "../api";
import { Columns, HBars } from "../components/SimpleCharts";
import { Spinner } from "../components/ui";

interface WsA {
  workspace: { id: string; name: string; plan: string };
  questions_per_day: { day: string; questions: number }[];
  usage_vs_limits: { item: string; used: number; limit: number }[];
  member_logins: { member: string; role: string; logins_30_days: number }[];
  uploads_by_status: { status: string; files: number }[];
  message_routes?: { route: string; messages: number }[];
}

export function Csv({ href }: { href: string }) {
  return <a className="btn ghost sm" href={href} download>Download CSV</a>;
}

function Panel({ title, csv, children }: { title: string; csv: string; children: React.ReactNode }) {
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}><h3 style={{ margin: 0 }}>{title}</h3><Csv href={csv} /></div>
      {children}
    </div>
  );
}

export function AnalyticsPage({ workspaceId }: { workspaceId?: string }) {
  const [a, setA] = useState<WsA | null>(null);
  const [err, setErr] = useState("");
  const qs = workspaceId ? `?workspace_id=${workspaceId}` : "";
  useEffect(() => { api.get<WsA>(`/api/analytics${qs}`).then(setA).catch((e) => setErr((e as Error).message)); }, [qs]);
  if (err) return <div className="page"><h1>Analytics</h1><div className="err">{err}</div></div>;
  if (!a) return <div className="page"><Spinner /></div>;
  const csv = (c: string) => `/api/analytics/csv/${c}${qs}`;
  return (
    <div className="page">
      <div className="page-head"><div><h1>Analytics</h1><p data-no-translate>{a.workspace.name}</p></div></div>
      <div className="grid g2">
        <Panel title="Questions per day (last 30 days)" csv={csv("questions_per_day")}>
          <Columns labels={a.questions_per_day.map((d) => d.day)} values={a.questions_per_day.map((d) => d.questions)} />
        </Panel>
        <Panel title="Usage against plan limits" csv={csv("usage_vs_limits")}>
          <HBars rows={a.usage_vs_limits.map((u) => ({ label: u.item, value: u.used, max: u.limit }))} />
        </Panel>
        <Panel title="Member activity (sign-ins, last 30 days)" csv={csv("member_logins")}>
          <HBars rows={a.member_logins.map((m) => ({ label: m.member, value: m.logins_30_days }))} />
        </Panel>
        <Panel title="Uploads by status" csv={csv("uploads_by_status")}>
          <HBars rows={a.uploads_by_status.map((u) => ({ label: u.status.charAt(0).toUpperCase() + u.status.slice(1), value: u.files }))} />
        </Panel>
        {a.message_routes && (
          <Panel title="Messages by route (last 30 days)" csv={csv("message_routes")}>
            <HBars rows={a.message_routes.map((r) => ({ label: r.route, value: r.messages }))} />
          </Panel>
        )}
      </div>
    </div>
  );
}

interface PlatformA {
  signups_per_week: { week: string; signups: number }[];
  active_workspaces_per_week: { week: string; active_workspaces: number }[];
  plan_mix: { plan: string; workspaces: number }[];
  blocked_attempts_per_week: { week: string; blocked: number }[];
  avg_questions_per_workspace_this_month: number;
  workspaces: { workspace_id: string; plan: string; active: boolean; questions_this_month: number }[];
}

export function PlatformAnalytics() {
  const [a, setA] = useState<PlatformA | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get<PlatformA>("/api/console/analytics").then(setA).catch((e) => setErr((e as Error).message)); }, []);
  if (err) return <div className="err">{err}</div>;
  if (!a) return <Spinner />;
  const csv = (c: string) => `/api/console/analytics/csv/${c}`;
  return (
    <>
      <p className="muted small">Workspace IDs only, never names or emails. Average questions per workspace this month: <b>{a.avg_questions_per_workspace_this_month}</b></p>
      <div className="grid g2">
        <Panel title="Sign-ups per week" csv={csv("signups_per_week")}>
          <Columns labels={a.signups_per_week.map((w) => w.week)} values={a.signups_per_week.map((w) => w.signups)} />
        </Panel>
        <Panel title="Active workspaces per week" csv={csv("active_workspaces_per_week")}>
          <Columns labels={a.active_workspaces_per_week.map((w) => w.week)} values={a.active_workspaces_per_week.map((w) => w.active_workspaces)} color="var(--chart-2)" />
        </Panel>
        <Panel title="Plan mix" csv={csv("plan_mix")}>
          <HBars rows={a.plan_mix.map((p) => ({ label: p.plan, value: p.workspaces }))} />
        </Panel>
        <Panel title="Blocked attempts per week" csv={csv("blocked_attempts_per_week")}>
          <Columns labels={a.blocked_attempts_per_week.map((w) => w.week)} values={a.blocked_attempts_per_week.map((w) => w.blocked)} color="var(--chart-3)" />
        </Panel>
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        <div className="row" style={{ justifyContent: "space-between" }}><h3 style={{ margin: 0 }}>Questions per workspace this month</h3><Csv href={csv("workspaces")} /></div>
        <table><thead><tr><th>Workspace ID</th><th>Plan</th><th>Active</th><th>Questions</th></tr></thead>
          <tbody>{a.workspaces.map((w) => <tr key={w.workspace_id}><td data-no-translate><code>{w.workspace_id}</code></td><td>{w.plan}</td><td>{w.active ? "Yes" : "No"}</td><td>{w.questions_this_month}</td></tr>)}</tbody></table>
      </div>
    </>
  );
}
