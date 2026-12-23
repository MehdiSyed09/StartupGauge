import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDate } from "../lib/format.js";
import { DomainChip, Spinner } from "../components/ui";
import type { Health } from "../types";

interface SettingsResp {
  keys: { gemini: string; groq: string };
  vector_store: string; embed_model: string; rerank_model: string; gemini_models: string; groq_models: string;
  params: Record<string, number>; eval_schedule_cron: string;
}
interface LogRow {
  id: number; created_at: string; question: string; confidence: number; confidence_label: string; agents: string[];
  provider: string; degraded: boolean; abstained: boolean; latency_ms: number; cached_from: number | null;
  gold_id: string | null; live_score: number | null; feedback: number | null;
}
interface TestRes { provider: string; ok: boolean; model?: string; ms?: number; detail: string }

const PARAM_HELP: Record<string, string> = {
  chunk_words: "Words per passage. Larger = more context per passage, fewer passages; smaller = more precise matches.",
  chunk_overlap_words: "Words shared between neighbouring passages so a fact on a boundary is not cut in half.",
  top_k_dense: "Candidates taken from meaning-based (vector) search. Raise as the corpus grows.",
  top_k_bm25: "Candidates taken from keyword search.",
  rrf_k: "Fusion constant that merges the two lists; higher = flatter weighting of ranks.",
  top_k_rerank: "Candidates the cross-encoder re-reads. The main cost of a query: raise for accuracy, lower for speed.",
  top_k_final: "Passages an agent receives. More = more context but more noise and cost.",
  max_chunks_per_doc: "Diversity: at most this many passages from one document.",
  bm25_k1: "Keyword search: how fast repeated words stop adding score.",
  bm25_b: "Keyword search: how much long passages are penalised.",
  router_max_agents: "Most specialists consulted for one question.",
  router_margin: "A second agent is consulted if its score is within this margin of the first.",
  abstain_rerank_logit: "If the best passage scores below this, the answer is 'not in our documents'. Calibrated on the test set; recalibrate when documents are added.",
  support_threshold: "Verifier: a sentence counts as supported above this match score.",
  cache_similarity: "A new question reuses a saved answer above this similarity.",
  hnsw_m: "pgvector index: links per node. Higher = better recall, more memory.",
  hnsw_ef_construction: "pgvector index build quality.",
  hnsw_ef_search: "pgvector search breadth per query. Raise when recall drops on a big corpus.",
};

export function SystemPage() {
  const [health, setHealth] = useState<Health | null>(null);
  const [s, setS] = useState<SettingsResp | null>(null);
  const [logs, setLogs] = useState<LogRow[]>([]);
  const [gem, setGem] = useState("");
  const [groq, setGroq] = useState("");
  const [testing, setTesting] = useState(false);
  const [tests, setTests] = useState<TestRes[]>([]);
  const [saved, setSaved] = useState("");
  const [idx, setIdx] = useState<{ current: string; options: Record<string, string> } | null>(null);
  const [idxPick, setIdxPick] = useState("");
  const [idxMsg, setIdxMsg] = useState("");
  const [idxBusy, setIdxBusy] = useState(false);
  const [audit, setAudit] = useState<{ id: number; at: string; action: string; detail: string; user_id: string | null }[]>([]);

  const load = () => {
    api.get<Health>("/api/health").then(setHealth).catch(() => {});
    api.get<SettingsResp>("/api/settings").then(setS).catch(() => {});
    api.get<LogRow[]>("/api/logs?limit=40").then(setLogs).catch(() => {});
    api.get<typeof audit>("/api/audit?limit=60").then(setAudit).catch(() => {});
    api.get<{ current: string; options: Record<string, string> }>("/api/settings/index")
      .then((r) => { setIdx(r); setIdxPick(r.current); }).catch(() => {});
  };
  useEffect(load, []);

  const saveKeys = async () => {
    await api.post("/api/settings/keys", { gemini: gem || null, groq: groq || null });
    setGem(""); setGroq(""); setSaved("Saved and encrypted on this computer.");
    load();
  };
  const switchIndex = async () => {
    setIdxBusy(true); setIdxMsg("");
    try {
      const r = await api.post<{ index: { vector_index: string }; rebuild_ms: number }>("/api/settings/index", { kind: idxPick });
      setIdxMsg(`Now using ${idx?.options[r.index.vector_index] ?? r.index.vector_index}. All agent indexes rebuilt in ${(r.rebuild_ms / 1000).toFixed(1)} s.`);
      load();
    } catch (e) { setIdxMsg(String(e)); } finally { setIdxBusy(false); }
  };
  const test = async () => {
    setTesting(true);
    try { setTests(await api.post<TestRes[]>("/api/settings/test")); } finally { setTesting(false); load(); }
  };

  return (
    <div className="page">
      <div className="page-head"><div><h1>System and keys</h1><p>AI providers, encrypted keys, search settings, the audit log and the question log.</p></div></div>

      <div className="grid g2" style={{ marginBottom: 18 }}>
        <div className="card">
          <h2>AI providers (fallback order)</h2>
          <table><tbody>
            {health?.providers.map((p, i) => (
              <tr key={p.provider}>
                <td style={{ width: 28 }}><b>{i + 1}</b></td>
                <td><b style={{ textTransform: "capitalize" }}>{p.provider}</b><div className="muted small wrap">{p.models.join(", ")}</div>
                  {p.last_error && <div className="bad small wrap">Last error: {p.last_error}</div>}</td>
                <td><span className={`badge ${p.status === "ready" ? "b-High" : p.status === "no key" ? "b-Not" : "b-Medium"}`}>{p.status}</span></td>
              </tr>
            ))}
          </tbody></table>
          <p className="muted small" style={{ marginTop: 10 }}>If Gemini fails (no internet, rate limit, outage) the same question goes to Groq, then to the local Qwen model through Ollama if it is installed, and if all fail the offline answerer replies with exact extracts. A provider that fails 3 times in a row is skipped for 60 seconds.</p>
          <button className="btn ghost sm" onClick={test} disabled={testing}>{testing ? <Spinner /> : null} Test connections</button>
          {tests.map((t) => (
            <div key={t.provider} className="small" style={{ marginTop: 6 }}>
              <b style={{ textTransform: "capitalize" }}>{t.provider}</b>: <span className={t.ok ? "ok" : "bad"}>{t.ok ? `OK (${t.model}, ${t.ms} ms)` : t.detail}</span>
            </div>
          ))}
        </div>
        <div className="card">
          <h2>API keys</h2>
          <p className="muted small">Gemini: free key from aistudio.google.com/apikey. Groq (backup): free key from console.groq.com/keys. Keys are encrypted (Fernet, AES) and stored only on this computer; the screen only ever shows the last 4 characters.</p>
          <div className="grid">
            <div><label>Gemini key {s?.keys.gemini && <span className="ok">· set ({s.keys.gemini})</span>}</label><input type="password" value={gem} onChange={(e) => setGem(e.target.value)} placeholder="Starts with AIza" /></div>
            <div><label>Groq key {s?.keys.groq && <span className="ok">· set ({s.keys.groq})</span>}</label><input type="password" value={groq} onChange={(e) => setGroq(e.target.value)} placeholder="Starts with gsk_" /></div>
          </div>
          <div className="row" style={{ marginTop: 10 }}><button className="btn" onClick={saveKeys} disabled={!gem && !groq}>Save keys</button><span className="ok small">{saved}</span></div>
        </div>
      </div>

      <div className="grid g2" style={{ marginBottom: 18 }}>
        <div className="card">
          <h2>Knowledge base</h2>
          {health && <>
            <p className="small">{health.index.documents} documents · {health.index.chunks.toLocaleString("en-GB")} passages · storage: <b>{health.index.vector_store}</b> · version <code>{health.index.version}</code></p>
            <div className="row">{Object.entries(health.index.by_domain).map(([d, n]) => <span key={d}><DomainChip domain={d} /> <span className="small">{n}</span></span>)}</div>
          </>}
          {idx && <div style={{ marginTop: 12 }}>
            <label>Vector index type</label>
            <div className="row">
              <select value={idxPick} onChange={(e) => setIdxPick(e.target.value)}>
                {Object.entries(idx.options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <button className="btn sm" onClick={switchIndex} disabled={idxBusy || idxPick === idx.current}>{idxBusy ? <Spinner /> : null} Switch and rebuild</button>
            </div>
            <p className="muted small" style={{ marginTop: 6 }}>FAISS Flat checks every vector (exact, best at our size). FAISS HNSW uses a layered graph of shortcuts: much faster on very large collections, with a small loss in recall. Results are compared on the Experiments page.</p>
            {idxMsg && <p className="ok small">{idxMsg}</p>}
          </div>}
          {s && <p className="muted small" style={{ marginTop: 10 }}>Embedding model: {s.embed_model} · Reranker: {s.rerank_model} (both run on this computer)<br />Weekly evaluation schedule (cron): <code>{s.eval_schedule_cron}</code></p>}
        </div>
        <div className="card">
          <h2>Search parameters</h2>
          <p className="muted small">These change as the number of documents grows. Edit them in the <code>.env</code> file; see docs/ARCHITECTURE.md.</p>
          <div style={{ maxHeight: 260, overflow: "auto" }}>
            <table><tbody>
              {s && Object.entries(s.params).map(([k, v]) => (
                <tr key={k}><td className="wrap">{PARAM_HELP[k] ?? k}<div className="muted small"><code>{k}</code></div></td><td><b>{v}</b></td></tr>
              ))}
            </tbody></table>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 18 }}>
        <h2>Audit log</h2>
        <p className="muted small">Sign-ups, sign-ins, key changes, document changes and account deletions. Questions are not shown here.</p>
        <div style={{ maxHeight: 280, overflow: "auto" }}>
          <table>
            <thead><tr><th>When</th><th>Action</th><th>Detail</th><th>User</th></tr></thead>
            <tbody>{audit.map((a) => (
              <tr key={a.id}><td className="small muted">{formatDate(a.at)}</td><td><code>{a.action}</code></td>
                <td className="small">{a.detail}</td><td className="small muted">{a.user_id ? a.user_id.slice(0, 8) : ""}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2>Recent questions</h2>
        <p className="muted small">Every question is logged with its agents, provider, confidence and feedback. Questions that match the test set are scored live.</p>
        <table>
          <thead><tr><th>When</th><th>Question</th><th>Agents</th><th>Confidence</th><th>Provider</th><th>Time</th><th>Notes</th></tr></thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.id}>
                <td className="small muted">{formatDate(l.created_at)}</td>
                <td>{l.question}</td>
                <td>{(l.agents ?? []).map((a) => <DomainChip key={a} domain={a} />)}</td>
                <td className="small">{l.abstained ? "not found" : `${l.confidence_label} ${Math.round(l.confidence * 100)}%`}</td>
                <td className="small">{l.degraded ? "offline (fallback)" : l.provider}</td>
                <td className="small">{(l.latency_ms / 1000).toFixed(1)} s</td>
                <td className="small">
                  {l.cached_from ? "reused answer " : ""}
                  {l.gold_id ? `test ${l.gold_id}: ${Math.round((l.live_score ?? 0) * 100)}% ` : ""}
                  {l.feedback === 1 ? "liked" : l.feedback === -1 ? "disliked" : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
