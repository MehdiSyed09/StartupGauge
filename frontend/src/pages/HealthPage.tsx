// Model health (super admin): is the system still doing its job? Quality gate, live drift and knowledge gaps.
// The loop: detect (this page) -> look (Question quality) -> fix (router examples, documents) -> check again (Evaluation).
import { useEffect, useState } from "react";
import { api } from "../api";
import type { Page } from "../App";
import { DomainChip, Icon, Spinner } from "../components/ui";
import { formatDate, pct } from "../lib/format.js";
import { t } from "../lib/i18n";

interface Check { part: string; metric: string; value: number | null; min: number; ok: boolean }
interface Run { id: number; created_at: string; trigger: string; passed: boolean; ai: boolean; checks: Check[] }
interface Signal { key: string; label: string; now: number | null; before: number | null; z: number; state: State }
type State = "steady" | "watch" | "drift" | "unknown";
interface Report {
  gate: Run | null; runs: Run[];
  drift: { questions_now: number; questions_before: number; min_questions: number; state: State; signals: Signal[];
    topics: { psi: number; state: State; agents: { agent: string; now: number; before: number }[] } };
  gaps: { count: number; topic: string; examples: string[]; agents: string[]; last: string }[];
}

const STATE: Record<State, [string, string]> = { steady: ["Steady", "st-open"], watch: ["Watch", "st-watch"], drift: ["Changed", "st-revoked"], unknown: ["Not enough questions yet", "st-used"] };
const METRIC: Record<string, string> = {
  "hit@1": "Right passage ranked first", "hit@6": "Right passage in the top 6", mrr: "Rank quality (MRR)", "ndcg@6": "Rank quality (nDCG)",
  routing_accuracy: "Right specialist", key_fact_correctness: "Key facts correct", citation_precision: "Citations on the right page",
  answer_rate_in_scope: "Startup questions answered", refusal_rate_out_of_scope: "Off-topic questions refused",
};
const chip = (s: State) => <span className={`chip ${STATE[s][1]}`}>{STATE[s][0]}</span>;

export function HealthPage({ go }: { go: (p: Page) => void }) {
  const [d, setD] = useState<Report | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.get<Report>("/api/monitor").then(setD).catch((e) => setErr((e as Error).message)); }, []);
  if (err) return <div className="page"><div className="err">{err}</div></div>;
  if (!d) return <div className="page"><Spinner /></div>;
  const g = d.gate;
  return (
    <div className="page">
      <h1>Model health</h1>
      <p className="muted">Is the system still answering as well as when we accepted it? It checks itself against the test set, against last month's questions, and against what people could not find.</p>

      <div className="health-top">
        <div className="card"><div className="muted small">Quality gate</div>
          <h2 className={!g ? "" : g.passed ? "ok" : "bad"}>{!g ? "No full test run yet" : g.passed ? "Passed" : "Failed"}</h2>
          {g && <p className="muted small">{t("Test run #{n}, {d}", { n: g.id, d: formatDate(g.created_at) })}</p>}</div>
        <div className="card"><div className="muted small">Real questions, last 7 days</div>
          <h2>{STATE[d.drift.state][0]}</h2>
          <p className="muted small">{t("{a} questions now, {b} in the 28 days before", { a: d.drift.questions_now, b: d.drift.questions_before })}</p></div>
        <div className="card"><div className="muted small">Topics we could not answer</div>
          <h2>{d.gaps.length}</h2><p className="muted small">Groups of similar questions, last 35 days</p></div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row"><h2>Quality gate</h2><span className="spacer" /><button className="btn ghost sm" onClick={() => go("eval")}>Run the test set</button></div>
        <p className="muted small">A test run fails if any score drops below the accepted minimum. The weekly GitHub check uses the same rule.</p>
        {!g ? <p className="muted">Run the full test set on the Evaluation page to see the result here.</p> : (
          <div className="table-wrap"><table><thead><tr><th>Score</th><th>This run</th><th>Minimum</th><th>Result</th></tr></thead><tbody>
            {g.checks.map((c) => <tr key={c.part + c.metric}><td>{METRIC[c.metric] ?? c.metric}</td><td>{pct(c.value)}</td><td className="muted">{pct(c.min)}</td><td className={c.ok ? "ok" : "bad"}>{c.ok ? "OK" : "Too low"}</td></tr>)}
          </tbody></table></div>
        )}
        {d.runs.length > 1 && <div className="gate-runs">{d.runs.slice().reverse().map((r) => <span key={r.id} className={r.passed ? "g-ok" : "g-bad"} title={`#${r.id} · ${formatDate(r.created_at)}`}>{r.id}</span>)}</div>}
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <h2>Real questions: this week and the month before</h2>
        <p className="muted small">{t("A change is only reported when it is unlikely to be chance (95% test) and both sides have at least {n} questions.", { n: d.drift.min_questions })}</p>
        <div className="table-wrap"><table><thead><tr><th>Signal</th><th>Last 7 days</th><th>28 days before</th><th>State</th></tr></thead><tbody>
          {d.drift.signals.map((s) => <tr key={s.key}><td>{s.label}</td><td>{pct(s.now, "None")}</td><td className="muted">{pct(s.before, "None")}</td><td>{chip(s.state)}</td></tr>)}
          <tr><td>Topics people ask about</td><td colSpan={2} className="muted small">{t("Difference score {n} (0.10 is noticeable, 0.25 is large)", { n: d.drift.topics.psi.toFixed(2) })}</td><td>{chip(d.drift.topics.state)}</td></tr>
        </tbody></table></div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="row"><h2>What people could not find</h2><span className="spacer" /><button className="btn ghost sm" onClick={() => go("quality")}>Open question quality</button></div>
        <p className="muted small">Failed questions grouped by meaning. A big group usually means a document is missing from the knowledge base.</p>
        {d.gaps.length === 0 && <p className="muted">Nothing to report: no failed questions in this period.</p>}
        {d.gaps.map((x) => (
          <div key={x.topic} className="gap-row">
            <span className="gap-n">{x.count}</span>
            <div><b dir="auto">{x.topic}</b>{x.examples.map((e) => <div key={e} className="muted small" dir="auto">{e}</div>)}
              <div className="row" style={{ marginTop: 6 }}>{x.agents.map((a) => <DomainChip key={a} domain={a} />)}</div></div>
          </div>
        ))}
        {d.gaps.length > 0 && <button className="btn sm" style={{ marginTop: 10 }} onClick={() => go("docs")}><Icon name="plus" size={15} /> Add a document</button>}
      </div>
    </div>
  );
}
