import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Page } from "../App";
import { DomainChip, Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";
import { formatDate } from "../lib/format.js";
import type { ChecklistItem, ProfileResponse } from "../types";
import { UsageBar, useWorkspace } from "./WorkspacePages";

/** Module 1: the dashboard's usage bar (questions and members against the plan). */
function WsUsage() {
  const { ws } = useWorkspace();
  return ws ? <UsageBar usage={ws.usage} compact /> : null;
}

interface ChecklistResponse { ready: boolean; items: ChecklistItem[]; created_at: string | null; rules_total: number }

const DONE_KEY = "sg_checklist_done";
function loadDone(): Record<string, boolean> {
  try { return JSON.parse(localStorage.getItem(DONE_KEY) || "{}"); } catch { return {}; }
}

export function StartupPage({ go, askAbout }: { go: (p: Page) => void; askAbout: (q: string) => void }) {
  const [p, setP] = useState<ProfileResponse | null>(null);
  const [cl, setCl] = useState<ChecklistResponse | null>(null);
  const [building, setBuilding] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState<Record<string, boolean>>(loadDone);
  const [filter, setFilter] = useState<"all" | "Required" | "Check" | "Opportunity">("all");

  const autoBuilt = useRef(false);
  useEffect(() => {
    api.get<ProfileResponse>("/api/profile").then((r) => {
      setP(r);
      if (r.completed) api.get<ChecklistResponse>("/api/checklist").then((c) => {
        setCl(c);
        if (!c.ready && !autoBuilt.current) { autoBuilt.current = true; void build(); }      // the first visit builds the checklist by itself
      }).catch(() => {});
    }).catch((e) => setErr(e.message));
  }, []);

  const build = async () => {
    setBuilding(true); setErr("");
    try { setCl(await api.post<ChecklistResponse>("/api/checklist")); } catch (e) { setErr((e as Error).message); } finally { setBuilding(false); }
  };
  const tick = (id: string) => {
    const d = { ...done, [id]: !done[id] };
    setDone(d);
    try { localStorage.setItem(DONE_KEY, JSON.stringify(d)); } catch { /* storage blocked */ }
  };

  if (!p) return <div className="page">{err ? <div className="err">{err}</div> : <Spinner />}</div>;
  if (!p.completed || !p.derived) {
    return (
      <div className="page">
        <WsUsage />
        <div className="card" style={{ textAlign: "center", padding: 40 }}>
          <h1>Tell us about your startup first</h1>
          <p className="muted">Four short steps. We then show which laws, taxes and standards apply to you, and which questions to ask next.</p>
          <button className="btn" onClick={() => go("profile")}>Answer the questions</button>
        </div>
      </div>
    );
  }
  const d = p.derived;
  const items = cl?.items ?? [];
  const shown = items.filter((x) => filter === "all" || x.kind === filter);
  const count = (k: string) => items.filter((x) => x.kind === k).length;
  const doneCount = items.filter((x) => done[x.id]).length;

  return (
    <div className="page">
      <div className="summary-card">
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
          <div>
            <div className="sector" dir="auto">{d.segment}</div>
            <h2 dir={p.answers.startup_name ? "auto" : undefined}>{(p.answers.startup_name as string) || "Your startup"}</h2>
          </div>
          <button className="btn ghost sm on-navy" onClick={() => go("profile")}>Edit answers</button>
        </div>
        <p dir="auto">{d.summary}</p>
        <div className="kpis">
          <div className="kpi"><b>{d.rules.length}</b><span>rules that may apply</span></div>
          {items.length > 0 && <div className="kpi"><b>{count("Required")}</b><span>things you must do</span></div>}
          <div className="kpi"><b>{d.agents.length}</b><span>specialist agents for you</span></div>
          <div className="kpi"><b>{d.documents.length}</b><span>most relevant documents</span></div>
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "1.6fr 1fr", gap: 18, marginTop: 18, alignItems: "start" }}>
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <h2 style={{ marginBottom: 2 }}>What applies to me</h2>
              <p className="muted small" style={{ margin: 0 }}>
                {cl?.ready ? t("Checked against the documents on {date}. {done} of {n} marked done.", { date: formatDate(cl.created_at), done: doneCount, n: items.length })
                  : "Each rule is checked against the documents and shown with the passage that supports it."}
              </p>
            </div>
            <button className="btn sm" disabled={building} onClick={build}>
              {building ? <><Spinner /> {t("Checking {n} rules", { n: d.rules.length })}</> : cl?.ready ? "Check again" : "Build my checklist"}
            </button>
          </div>
          {err && <div className="err" style={{ marginTop: 12 }}>{err}</div>}
          {building && <p className="muted small">This takes about half a minute: every rule is searched in the documents and the best passage is quoted.</p>}
          {items.length > 0 && (
            <>
              <div className="row" style={{ margin: "14px 0 4px", gap: 6 }}>
                {(["all", "Required", "Check", "Opportunity"] as const).map((k) => (
                  <button key={k} className={`btn sm ${filter === k ? "" : "ghost"}`} onClick={() => setFilter(k)}>
                    {`${t(k === "all" ? "All" : k === "Required" ? "Must do" : k === "Check" ? "Check" : "Opportunities")} (${k === "all" ? items.length : count(k)})`}
                  </button>
                ))}
              </div>
              {shown.map((x) => (
                <div key={x.id} className="check-item" style={{ opacity: done[x.id] ? 0.6 : 1 }}>
                  <input type="checkbox" className="tick" checked={!!done[x.id]} onChange={() => tick(x.id)} title="Mark as done" />
                  <div>
                    <div className="row" style={{ gap: 8 }}>
                      <span className={`kind k-${x.kind}`}>{x.kind === "Required" ? "Must do" : x.kind === "Check" ? "Check" : "Opportunity"}</span>
                      <b dir="auto" style={{ textDecoration: done[x.id] ? "line-through" : "none" }}>{x.title}</b>
                    </div>
                    <div className="small" dir="auto" style={{ marginTop: 4 }}>{x.why}</div>
                    {x.source ? (
                      <div className="quote" dir="auto">"{x.source.quote}"<div className="muted" style={{ marginTop: 4 }}>
                        {x.source.title}{x.source.section ? `, ${x.source.section}` : ""}, page {x.source.page_start}</div></div>
                    ) : <div className="muted small" style={{ marginTop: 6 }}>No exact passage found in the documents yet. Ask a specialist to be sure.</div>}
                    {x.note && <div className="warn small" style={{ marginTop: 6 }}>{x.note}</div>}
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" }}>
                    <DomainChip domain={x.agent} label={x.agent_name} />
                    {x.question && <button className="btn ghost sm" onClick={() => askAbout(x.question!)}>Ask about this</button>}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <WsUsage />
          <div className="card">
            <h2>Questions to ask next</h2>
            <p className="muted small">Picked from your answers. Click one to ask it.</p>
            <div className="q-list">
              {p.recommended.map((r) => (
                <button key={r.question} className="q-item" onClick={() => askAbout(r.question)}>
                  <b dir="auto">{r.question}</b><span dir="auto">{r.why}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="card">
            <h2>Your specialists</h2>
            <div className="row" style={{ gap: 6 }}>{d.agents.map((a, j) => <DomainChip key={a} domain={a} label={d.agent_names[j]} />)}</div>
            <h3 style={{ marginTop: 16 }}>Documents most related to your startup</h3>
            <ul className="small" style={{ paddingLeft: 18, margin: 0 }}>
              {d.documents.map((x) => <li key={x.doc_id} dir="auto" style={{ marginBottom: 4 }}>{x.title}</li>)}
            </ul>
          </div>
          <div className="card">
            <div className="row"><span className="guide-ico"><Icon name="book" /></span><h2 style={{ margin: 0 }}>Funding and pitching</h2></div>
            <p className="muted small">Where to find investors in Pakistan, what they ask, and how to build a pitch deck.</p>
            <button className="btn ghost sm" onClick={() => go("guides")}>Open the guides</button>
          </div>
        </div>
      </div>
    </div>
  );
}
