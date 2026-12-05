// Question quality: problem questions (not found, low confidence, thumbs down, declined, blocked, no AI, slow).
// Super admin: every organization, plus the fixes that reach everyone (router examples, test set, re-index).
// Organization admin: their own team's questions only; they can re-check and mark them, not change shared parts.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Columns, HBars } from "../components/SimpleCharts";
import { Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";
import { formatDate } from "../lib/format.js";

interface Recheck { at: string; route: string; label: string; confidence: number; solved: boolean; kinds: string[]; answer: string }
interface Item {
  log_id: number; created_at: string; question: string; language: string; kinds: string[]; label: string; confidence: number | null;
  agents: string[]; route: string; workspace_id: string | null; workspace: string | null; feedback_note: string | null;
  status: "open" | "fixed" | "ignored"; note: string | null; recheck: Recheck | null;
}
interface WsRow { workspace_id: string | null; name: string; questions: number; problems: number; open: number; rate: number }
interface Q {
  scope: string; is_super: boolean; days: number;
  totals: { questions: number; problems: number; open: number; rate: number };
  by_kind: { kind: string; label: string; count: number }[];
  by_workspace: WsRow[]; by_agent: { agent: string; count: number }[]; per_day: { day: string; problems: number }[];
  items: Item[]; kinds: Record<string, string>; teach: Record<string, string>;
}
interface Progress { running: boolean; total: number; done: number; solved: number }
interface OrgDocs {
  files_by_status: Record<string, number>; passages: number; organizations_with_documents: number;
  reindex: { running: boolean; queued: number; done: number; failed: number; finished_at: string | null };
}
interface Example { id: number; route: string; label: string; text: string; created_at: string }

const pct = (x: number) => `${Math.round(x * 100)}%`;

export function QualityPage() {
  const [days, setDays] = useState(30);
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("open");
  const [org, setOrg] = useState("");
  const [text, setText] = useState("");
  const [d, setD] = useState<Q | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [rc, setRc] = useState<Progress | null>(null);
  const [docs, setDocs] = useState<OrgDocs | null>(null);
  const [examples, setExamples] = useState<Example[]>([]);

  const qs = `days=${days}&kind=${kind}&status=${status}${org ? `&workspace_id=${org}` : ""}&q=${encodeURIComponent(text)}`;
  const load = useCallback(() => api.get<Q>(`/api/quality?${qs}`).then((x) => { setD(x); setErr(""); })
    .catch((e) => setErr((e as Error).message)), [qs]);
  const sup = !!d?.is_super;
  const loadExtra = useCallback(() => {
    api.get<Progress>(`/api/quality/recheck${org ? `?workspace_id=${org}` : ""}`).then(setRc).catch(() => null);
    if (!sup) return;                               // super admin only: organization documents and router examples
    api.get<OrgDocs>("/api/console/org-documents").then(setDocs).catch(() => setDocs(null));
    api.get<Example[]>("/api/quality/examples").then(setExamples).catch(() => setExamples([]));
  }, [org, sup]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (d) loadExtra(); }, [loadExtra, d === null]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                  // follow background jobs until they finish
    if (!rc?.running && !docs?.reindex.running) return;
    const tm = setTimeout(() => { loadExtra(); load(); }, 2500);
    return () => clearTimeout(tm);
  }, [rc, docs, loadExtra, load]);

  const run = async (fn: () => Promise<unknown>, ok: string, id?: number) => {
    setMsg(null); if (id) setBusy(id);
    try { await fn(); setMsg({ ok: true, text: ok }); await load(); loadExtra(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    setBusy(null);
  };

  if (err) return <div className="page"><h1>Question quality</h1><div className="err">{err}</div></div>;
  if (!d) return <div className="page"><Spinner /></div>;

  return (
    <div className="page">
      <div className="page-head"><div><h1>Question quality</h1>
        <p>{sup ? t("Problem questions from every organization. Fix the cause once (documents, router or test set), re-check, and the fix reaches every organization.")
          : t("Questions from your team that did not get a good answer. The StartupGauge team sees them too and fixes shared problems.")}</p></div>
        <a className="btn ghost sm" href={`/api/quality/csv?days=${days}&kind=${kind}&status=${status}${org ? `&workspace_id=${org}` : ""}`} download>
          <Icon name="download" size={14} /> Download CSV</a></div>

      <div className="metrics">
        <div className="metric"><div className="k">{t("Questions, last {n} days", { n: d.days })}</div><div className="v">{d.totals.questions}</div></div>
        <div className="metric"><div className="k">Problem questions</div><div className="v">{d.totals.problems}</div></div>
        <div className="metric"><div className="k">Problem rate</div><div className="v">{pct(d.totals.rate)}</div></div>
        <div className="metric"><div className="k">Still open</div><div className="v">{d.totals.open}</div></div>
      </div>

      {sup && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3>Updates for every organization</h3>
          <p className="muted small">{t("After you change the shared documents, the router or the AI settings, apply it everywhere: re-index every organization's files with the current pipeline, then re-check the open problem questions.")}</p>
          {docs && (
            <p className="small">{t("Organizations with their own documents: {o}. Files ready: {r}, failed: {f}, waiting: {w}. Passages: {p}.", {
              o: docs.organizations_with_documents, r: docs.files_by_status.ready ?? 0, f: docs.files_by_status.failed ?? 0,
              w: (docs.files_by_status.stored ?? 0) + (docs.files_by_status.processing ?? 0), p: docs.passages })}</p>
          )}
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button className="btn ghost" disabled={docs?.reindex.running} onClick={() => run(() => api.post("/api/console/org-documents/reindex"), t("Re-index started."))}>
              <Icon name="refresh" size={15} /> Re-index every organization's documents</button>
            {docs?.reindex.running && <span className="chip">{t("Re-indexing {a} of {b}", { a: docs.reindex.done, b: docs.reindex.queued })}</span>}
          </div>
        </div>
      )}

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <div><h3 style={{ margin: 0 }}>Re-check open problems</h3>
            <p className="muted small" style={{ margin: "4px 0 0" }}>{t("Runs every open problem question again with the current system. Nothing is saved to the statistics.")}</p></div>
          <button className="btn" disabled={rc?.running} onClick={() => run(() => api.post("/api/quality/recheck", { workspace_id: org || null }), t("Re-check started."))}>
            <Icon name="refresh" size={15} /> Re-check open problems</button>
        </div>
        {rc && rc.total > 0 && <p className="small" style={{ marginBottom: 0 }}>{rc.running
          ? t("Re-checking {a} of {b}...", { a: rc.done, b: rc.total })
          : t("Last re-check: {s} of {b} now answered well.", { s: rc.solved, b: rc.total })}</p>}
      </div>

      <div className="grid g2" style={{ marginTop: 16 }}>
        <div className="card"><h3>Problems by type</h3>
          <HBars rows={d.by_kind.map((k) => ({ label: t(k.label), value: k.count }))} /></div>
        <div className="card"><h3>Problems per day</h3>
          <Columns labels={d.per_day.map((x) => x.day)} values={d.per_day.map((x) => x.problems)} height={170} /></div>
        <div className="card"><h3>By agent</h3>
          {!d.by_agent.length ? <p className="muted">No problem questions.</p>
            : <HBars rows={d.by_agent.map((a) => ({ label: t(a.agent), value: a.count }))} />}</div>
      </div>
        {sup && (
          <div className="card" style={{ marginTop: 16 }}><h3>By organization</h3>
            {!d.by_workspace.length ? <p className="muted">No questions yet.</p> : (
              <table><thead><tr><th>Organization</th><th>Questions</th><th>Problems</th><th>Rate</th><th>Open</th><th /></tr></thead>
                <tbody>{d.by_workspace.map((w) => (
                  <tr key={w.workspace_id ?? "none"}>
                    <td data-no-translate>{w.workspace_id ? w.name : t("No workspace")}</td><td>{w.questions}</td><td>{w.problems}</td>
                    <td>{pct(w.rate)}</td><td>{w.open}</td>
                    <td style={{ textAlign: "end" }}>{w.workspace_id && <button className="btn ghost sm" onClick={() => setOrg(org === w.workspace_id ? "" : w.workspace_id!)}>
                      {org === w.workspace_id ? t("Show all") : t("Only this")}</button>}</td>
                  </tr>))}</tbody></table>)}
          </div>
        )}

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} style={{ width: "auto" }} aria-label="Period">
            <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option></select>
          <select value={kind} onChange={(e) => setKind(e.target.value)} style={{ width: "auto" }} aria-label="Problem type">
            <option value="">All problem types</option>
            {Object.entries(d.kinds).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select>
          <select value={status} onChange={(e) => setStatus(e.target.value)} style={{ width: "auto" }} aria-label="Status">
            <option value="open">Open</option><option value="fixed">Fixed</option><option value="ignored">Ignored</option><option value="all">All</option></select>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search the questions" style={{ flex: 1, minWidth: 160 }} />
        </div>
        {msg && <div className={msg.ok ? "okbox" : "err"} style={{ marginBottom: 10 }}>{msg.text}</div>}
        {!d.items.length ? <p className="muted">No problem questions here. Good.</p> : (
          <table className="quality-table">
            <thead><tr><th>Question</th><th>Answer</th><th>Status</th><th /></tr></thead>
            <tbody>{d.items.map((i) => (
              <tr key={i.log_id}>
                <td>
                  <span data-no-translate dir="auto">{i.question}</span>
                  <div className="muted small">{formatDate(i.created_at)}{sup && i.workspace ? <> · <span data-no-translate>{i.workspace}</span></> : null}</div>
                  <div style={{ marginTop: 4 }}>{i.kinds.map((k) => <span key={k} className="chip" style={{ margin: "0 4px 4px 0" }}>{t(d.kinds[k] ?? k)}</span>)}</div>
                  {i.feedback_note && <div className="muted small" data-no-translate>"{i.feedback_note}"</div>}
                  {i.recheck && (
                    <div className="small">
                      {i.recheck.solved ? <span className="ok"><Icon name="check" size={13} /> {t("Re-checked: answered well now")}</span>
                        : <span className="bad">{t("Re-checked: still {k}", { k: i.recheck.kinds.map((k) => t(d.kinds[k] ?? k)).join(", ").toLowerCase() || t(i.recheck.label) })}</span>}
                    </div>)}
                  {i.note && <div className="muted small" data-no-translate>{i.note}</div>}
                </td>
                <td className="small">{t(i.label)}{i.agents.length ? <div className="muted">{i.agents.map((a) => t(a)).join(", ")}</div> : null}</td>
                <td>
                  <select value={i.status} aria-label="Status" style={{ width: "auto" }}
                    onChange={(e) => run(() => api.put(`/api/quality/${i.log_id}`, { status: e.target.value }), t("Saved."), i.log_id)}>
                    <option value="open">Open</option><option value="fixed">Fixed</option><option value="ignored">Ignored</option></select>
                </td>
                <td className="q-actions">
                  <button className="btn ghost sm" disabled={busy === i.log_id}
                    onClick={() => run(() => api.post(`/api/quality/${i.log_id}/recheck`), t("Re-checked with the current system."), i.log_id)}>
                    <Icon name="refresh" size={13} /> {busy === i.log_id ? t("Checking") : t("Re-check")}</button>
                  {sup && <>
                    <select value="" aria-label="Teach the router"
                      onChange={(e) => e.target.value && run(() => api.post(`/api/quality/${i.log_id}/teach`, { route: e.target.value }),
                        t("Router updated for every organization. Re-check to see the effect."), i.log_id)}>
                      <option value="">Teach the router</option>
                      {Object.entries(d.teach).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select>
                    <button className="btn ghost sm" title="Propose this question for the evaluation test set"
                      onClick={() => run(() => api.post(`/api/quality/${i.log_id}/test-set`), t("Added to the test set candidates (Evaluation page)."), i.log_id)}>
                      <Icon name="plus" size={13} /> Add to test set</button>
                  </>}
                </td>
              </tr>))}</tbody>
          </table>)}
      </div>

      {sup && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3>Router examples added by the super admin</h3>
          <p className="muted small">{t("Each one applies to every organization. Remove one to undo it.")}</p>
          {!examples.length ? <p className="muted">None yet.</p> : (
            <table><thead><tr><th>Question</th><th>Route</th><th>Added</th><th /></tr></thead>
              <tbody>{examples.map((e) => (
                <tr key={e.id}><td data-no-translate dir="auto">{e.text}</td><td>{t(e.label)}</td><td>{formatDate(e.created_at)}</td>
                  <td style={{ textAlign: "end" }}><button className="btn ghost sm" onClick={() => run(() => api.del(`/api/quality/examples/${e.id}`), t("Example removed."))}>
                    <Icon name="trash" size={14} /> Remove</button></td></tr>))}</tbody></table>)}
        </div>
      )}
    </div>
  );
}
