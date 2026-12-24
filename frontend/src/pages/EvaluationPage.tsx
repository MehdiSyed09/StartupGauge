import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { LineChart } from "../components/LineChart";
import { DomainChip, Icon, Metric, Spinner } from "../components/ui";
import { formatDate } from "../lib/format.js";
import { t } from "../lib/i18n";
import type { Candidate, EvalRunSummary, GoldItem, Health } from "../types";

type Row = Record<string, unknown> & { id: string; question: string; domain?: string; answerable: boolean };
type Tab = "results" | "testset" | "candidates";

// [key, plain name, what it means, how to show it]
type MetricRow = [string, string, string, ("pct" | "ms" | "num")?];
const SEARCH: MetricRow[] = [
  ["hit@1", "Right passage first", "hit@1"], ["hit@3", "Right passage in the first 3", "hit@3"], ["hit@6", "Right passage found", "hit@6: among the 6 passages the agent reads"],
  ["recall@6", "Reference pages found", "recall@6"], ["precision@6", "Passages that are relevant", "precision@6"],
  ["mrr", "How high the right passage stands", "MRR: 1 means always first", "num"], ["ndcg@6", "Quality of the whole ranking", "nDCG@6", "num"],
  ["routing_accuracy", "Right specialist chosen", "routing accuracy"], ["global_hit@6_no_router", "Found without the router", "same search, no nudge from the router"],
  ["retrieval_p50_ms", "Typical search time", "p50", "ms"], ["retrieval_p95_ms", "Slowest 5% of searches", "p95", "ms"],
];
const WRITING: MetricRow[] = [
  ["key_fact_correctness", "Key facts in the answer", "against the reference answers"], ["faithfulness", "Sentences backed by a source", "faithfulness"],
  ["citation_precision", "Citations that are relevant", "citation precision"], ["answer_relevancy", "Answer stays on the question", "answer relevancy"],
  ["llm_judge_correctness", "Graded by a second AI model", "LLM judge"], ["answer_rate_in_scope", "Startup questions answered", "answer rate"],
  ["refusal_rate_out_of_scope", "Other questions refused", "refusal rate"], ["degraded_rate", "Answered without the AI writer", "because it could not be reached"],
  ["latency_p50_ms", "Typical answer time", "p50", "ms"], ["latency_p95_ms", "Slowest 5% of answers", "p95", "ms"],
];
const showMetric = (v: unknown, fmt: MetricRow[3] = "pct") => (typeof v !== "number" ? "Not run" : fmt === "ms" ? `${Math.round(v).toLocaleString("en-GB")} ms` : fmt === "num" ? v.toFixed(3) : `${Math.round(v * 100)}%`);

function MetricTable({ title, rows, values }: { title: string; rows: MetricRow[]; values: Record<string, unknown> }) {
  return (
    <div className="card">
      <h2>{title}</h2>
      <table className="metric-table"><tbody>
        {rows.map(([k, name, note, fmt]) => <tr key={k}><td>{name}<div className="muted small">{note}</div></td><td><b>{showMetric(values[k], fmt)}</b></td></tr>)}
      </tbody></table>
    </div>
  );
}

const FULL = 40;       // fewer questions than this is a quick sample
/** Who wrote the answers of a run: a score with an AI model and a score without one cannot be compared. */
function writer(r: EvalRunSummary): string {
  const by = r.metrics.generator?.providers as Record<string, number> | undefined;
  if (!by) return t("search only");
  const ai = (["gemini", "groq", "ollama"] as const).filter((k) => by[k]).map((k) => ({ gemini: "Gemini", groq: "Groq", ollama: "Ollama" }[k]));
  return ai.length ? t("answers by {ai}", { ai: ai.join(", ") }) : t("answers without AI");
}

export function EvaluationPage() {
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [picked, setPicked] = useState<number | null>(null);        // null: the newest full run
  const before = useRef<number | null>(null);                       // newest run when the button was clicked
  const [detail, setDetail] = useState<{ id: number; report: { rows: Row[] } } | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [tab, setTab] = useState<Tab>("results");
  const [gold, setGold] = useState<GoldItem[]>([]);
  const [cands, setCands] = useState<Candidate[]>([]);
  const [onlyFails, setOnlyFails] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    const [r, h] = await Promise.all([api.get<EvalRunSummary[]>("/api/eval/runs"), api.get<Health>("/api/health")]);
    setRuns(r);
    setHealth(h);
    if (before.current !== null && !h.eval_running.active && r.length && r[0].id !== before.current) { before.current = null; setPicked(r[0].id); }
  }, []);

  const run = runs.find((r) => r.id === picked) ?? runs.find((r) => r.metrics.generator && r.n_questions >= FULL) ?? runs[0];

  useEffect(() => { load().catch(() => {}); }, [load]);
  useEffect(() => {
    if (!run) return;
    let here = true;
    api.get<{ id: number; report: { rows: Row[] } }>(`/api/eval/runs/${run.id}`).then((d) => { if (here) setDetail(d); }).catch(() => {});
    return () => { here = false; };
  }, [run?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!health?.eval_running.active) return;
    const t = setInterval(() => load().catch(() => {}), 2500);
    return () => clearInterval(t);
  }, [health?.eval_running.active, load]);
  useEffect(() => {
    if (tab === "testset") api.get<GoldItem[]>("/api/eval/gold").then(setGold).catch(() => {});
    if (tab === "candidates") api.get<Candidate[]>("/api/eval/candidates").then(setCands).catch(() => {});
  }, [tab]);

  const start = async (retrieval_only: boolean) => {
    setErr("");
    try { before.current = runs[0]?.id ?? 0; await api.post("/api/eval/run", { retrieval_only }); await load(); } catch (e) { setErr((e as Error).message); }
  };

  const running = health?.eval_running;
  const chartRuns = [...runs].reverse().slice(-12);
  const gen = run?.metrics.generator as Record<string, number | null> | undefined;
  const rows = (detail?.report.rows ?? []).filter((r) => !onlyFails || (r.answerable ? !r["hit@6"] || (r.key_fact_score as number) < 1 || r.abstention_correct === 0 : r.abstention_correct === 0));

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Evaluation</h1>
          <p>Asks the whole test set and scores the search and the answers. Runs by itself every week{health?.next_weekly_eval ? ` ${t("(next: {d})", { d: `\u2066${formatDate(health.next_weekly_eval)}\u2069` })}` : ""}.</p>
          <p className="muted small">If the app was closed at that time, the next start checks the search only and does not use your AI key.</p>
        </div>
        <div className="row">
          <button className="btn ghost" disabled={running?.active} onClick={() => start(true)}><Icon name="play" size={14} /> Quick check (retrieval only)</button>
          <button className="btn" disabled={running?.active} onClick={() => start(false)}><Icon name="play" size={14} /> Full evaluation</button>
        </div>
      </div>
      {err && <div className="err" style={{ marginBottom: 12 }}>{err}</div>}
      {running?.active && (
        <div className="card row" style={{ marginBottom: 16 }}>
          <Spinner /> Running {running.progress}/{running.total} questions
          <div style={{ flex: 1 }}><div className="bar"><i style={{ width: `${(running.progress / Math.max(1, running.total)) * 100}%` }} /></div></div>
        </div>
      )}

      <div className="tabs">
        {(["results", "testset", "candidates"] as Tab[]).map((t) => (
          <button key={t} className={`tab ${tab === t ? "on" : ""}`} onClick={() => setTab(t)}>
            {{ results: "Results", testset: "Test set", candidates: "New question candidates" }[t]}
          </button>
        ))}
      </div>

      {tab === "results" && (!run ? <div className="card">No evaluation yet. Click <b>Quick check</b> to run one.</div> : (
        <>
          <div className="row run-pick">
            <label htmlFor="run">Test run</label>
            <select id="run" data-no-translate value={run.id} onChange={(e) => setPicked(Number(e.target.value))}>
              {runs.map((r) => <option key={r.id} value={r.id}>{`\u2066#${r.id} · ${formatDate(r.created_at)}\u2069 · ${writer(r)}`}</option>)}
            </select>
            <span className="muted small">{t("{n} questions: {a} to answer, {b} to refuse", { n: run.metrics.dataset.questions, a: run.metrics.dataset.answerable, b: run.metrics.dataset.unanswerable })}</span>
            <span className="spacer" />
            <button className="btn ghost sm" onClick={() => {
              const rows: string[][] = [["part", "metric", "value"]];
              for (const part of ["retriever", "generator", "dataset"] as const) {
                const m = (run.metrics as Record<string, unknown>)[part] as Record<string, unknown> | undefined;
                if (m) for (const [k, v] of Object.entries(m)) if (v === null || typeof v !== "object") rows.push([part, k, v === null ? "not run" : String(v)]);
              }
              const url = URL.createObjectURL(new Blob(["\ufeff" + rows.map((r) => r.join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }));
              const a = document.createElement("a"); a.href = url; a.download = `startupgauge_evaluation_run_${run.id}.csv`; a.click();
              setTimeout(() => URL.revokeObjectURL(url), 1000);
            }}>Download results (CSV)</button>
          </div>
          <div className="grid g4" style={{ marginBottom: 18 }}>
            <Metric k="Right passage found" v={run.metrics.retriever["hit@6"]} hint="Among the 6 the agent reads" />
            <Metric k="Right passage first" v={run.metrics.retriever["hit@1"]} hint="Top of the list" />
            <Metric k="Key facts in the answer" v={gen?.key_fact_correctness as number | null} hint="Against the reference answers" />
            <Metric k="Other questions refused" v={gen?.refusal_rate_out_of_scope as number | null} hint="Off-topic questions" />
          </div>
          <div className="grid g2" style={{ marginBottom: 18, alignItems: "start" }}>
            <MetricTable title="Search" rows={SEARCH} values={run.metrics.retriever} />
            {gen ? <MetricTable title="Answers" rows={WRITING} values={gen} />
              : <div className="card"><h2>Answers</h2><p className="muted">This was a quick check of the search only. Run a full evaluation to score the answers.</p></div>}
          </div>

          {chartRuns.length > 1 && (
            <div className="card" style={{ marginBottom: 18 }}>
              <h2>Trend over runs</h2>
              <LineChart labels={chartRuns.map((r) => `#${r.id}`)} series={[
                { name: "Right passage found", values: chartRuns.map((r) => r.metrics.retriever["hit@6"] ?? null) },
                { name: "How high it stands", values: chartRuns.map((r) => r.metrics.retriever.mrr ?? null) },
                { name: "Backed by a source", values: chartRuns.map((r) => (r.metrics.generator?.faithfulness as number) ?? null) },
                { name: "Key facts", values: chartRuns.map((r) => (r.metrics.generator?.key_fact_correctness as number) ?? null) },
              ]} />
            </div>
          )}

          <div className="card">
            <div className="row" style={{ marginBottom: 6 }}>
              <h2 style={{ margin: 0 }}>Per question (run #{detail?.id})</h2>
              <span className="spacer" />
              <label className="row" style={{ margin: 0 }}><input type="checkbox" style={{ width: "auto" }} checked={onlyFails} onChange={(e) => setOnlyFails(e.target.checked)} /> only problems</label>
            </div>
            <table>
              <thead><tr><th>ID</th><th>Question</th><th>Agent</th><th>Found (rank)</th><th>Key facts</th><th>Grounded</th><th>Scope</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="small">{r.id}</td>
                    <td>{r.question}</td>
                    <td>{(r.routed_agents as string[] | undefined)?.map((a) => <DomainChip key={a} domain={a} />)}</td>
                    <td>{r.answerable ? (r["hit@6"] ? <span className="ok">rank {String(r.first_relevant_rank)}</span> : <span className="bad">missed</span>) : "n/a"}</td>
                    <td>{r.key_fact_score !== undefined ? `${Math.round((r.key_fact_score as number) * 100)}%` : "n/a"}</td>
                    <td>{r.faithfulness !== undefined && r.faithfulness !== null ? `${Math.round((r.faithfulness as number) * 100)}%` : "n/a"}</td>
                    <td>{r.abstention_correct === undefined ? "n/a" : r.abstention_correct ? <span className="ok">correct</span> : <span className="bad">{r.answerable ? "refused" : "answered"}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ))}

      {tab === "testset" && (
        <div className="card">
          <p className="muted small">{gold.length} questions. Answerable ones list the gold document, page and key facts; out-of-scope ones must be refused. New questions come from the Candidates tab.</p>
          <table>
            <thead><tr><th>ID</th><th>Question</th><th>Domain</th><th>Gold source</th><th>Key facts</th></tr></thead>
            <tbody>
              {gold.map((g) => (
                <tr key={g.id}>
                  <td className="small">{g.id}</td>
                  <td>{g.question}</td>
                  <td>{g.domain ? <DomainChip domain={g.domain} /> : <span className="chip">out of scope</span>}</td>
                  <td className="small">{g.gold_docs?.join(", ")}{g.gold_pages?.length ? ` p.${g.gold_pages.join(",")}` : ""}</td>
                  <td className="small">{g.key_facts?.map((k) => (Array.isArray(k) ? k[0] : k)).join(" · ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "candidates" && <Candidates cands={cands} reload={() => api.get<Candidate[]>("/api/eval/candidates").then(setCands)} />}
    </div>
  );
}

function Candidates({ cands, reload }: { cands: Candidate[]; reload: () => void }) {
  const [q, setQ] = useState("");
  const add = async () => { if (q.trim()) { await api.post("/api/eval/candidates", { question: q.trim() }); setQ(""); reload(); } };
  return (
    <div className="grid">
      <div className="card">
        <p className="muted small">Questions waiting for review. They come from "helpful" and "not helpful" feedback, from AI-drafted questions for new or under-tested documents, or are typed here. Approving adds them to the test set, so the test set grows every week.</p>
        <div className="row"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a new test question" style={{ flex: 1 }} /><button className="btn" onClick={add}>Add</button></div>
      </div>
      {cands.length === 0 && <div className="card muted">Nothing waiting for review.</div>}
      {cands.map((c) => <CandidateCard key={c.id} c={c} reload={reload} />)}
    </div>
  );
}

function CandidateCard({ c, reload }: { c: Candidate; reload: () => void }) {
  const [question, setQuestion] = useState(c.question);
  const [answer, setAnswer] = useState(c.answer);
  const [docs, setDocs] = useState((c.doc_ids ?? []).join(", "));
  const [facts, setFacts] = useState((c.key_facts ?? []).map((k) => (Array.isArray(k) ? k.join(" | ") : k)).join("\n"));
  const [answerable, setAnswerable] = useState(true);
  const approve = async () => {
    await api.post(`/api/eval/candidates/${c.id}/approve`, {
      question, answer, answerable,
      doc_ids: docs.split(",").map((d) => d.trim()).filter(Boolean),
      key_facts: facts.split("\n").map((l) => l.split("|").map((x) => x.trim()).filter(Boolean)).filter((x) => x.length),
    });
    reload();
  };
  return (
    <div className="card">
      <div className="row" style={{ marginBottom: 8 }}><span className="chip">{c.source}</span><span className="muted small">{formatDate(c.created_at)}</span></div>
      <div className="grid g2">
        <div><label>Question</label><input value={question} onChange={(e) => setQuestion(e.target.value)} /></div>
        <div><label>Gold document ids (comma separated)</label><input value={docs} onChange={(e) => setDocs(e.target.value)} /></div>
        <div><label>Reference answer</label><textarea rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} /></div>
        <div><label>Key facts (one per line; alternatives separated by |)</label><textarea rows={3} value={facts} onChange={(e) => setFacts(e.target.value)} placeholder={"thirty days | 30 days\nregistrar"} /></div>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <label className="row" style={{ margin: 0 }}><input type="checkbox" style={{ width: "auto" }} checked={!answerable} onChange={(e) => setAnswerable(!e.target.checked)} /> out of scope (must be refused)</label>
        <span className="spacer" />
        <button className="btn ghost sm" onClick={async () => { await api.post(`/api/eval/candidates/${c.id}/reject`); reload(); }}>Reject</button>
        <button className="btn sm" onClick={approve}>Approve into test set</button>
      </div>
    </div>
  );
}
