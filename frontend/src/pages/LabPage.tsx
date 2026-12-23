// RAG lab (super admin): one question, every retrieval step in the open, and the same question through other set-ups.
// No AI model is called and nothing is saved, so it works without internet (good for a demo).
import { useState } from "react";
import { api } from "../api";
import { Bar, DomainChip, Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";

interface Row { idx: number; title: string; section: string; domain: string; pages: number[]; text: string; score: number; kind: string; from?: number | null; part?: string | null }
interface Lab {
  question: string; parts: string[]; expanded: string | null; kind: { route: string; label: string; reason: string };
  router: { key: string; name: string; score: number; chosen: boolean }[]; team: string[]; enough: boolean; threshold: number;
  methods: { key: string; rows: Row[] }[]; timings: Record<string, number>;
}

const METHOD: Record<string, [string, string]> = {
  final: ["What StartupGauge uses", "All documents, meaning search, then the reranker reads question and passage together. The router only nudges."],
  meaning: ["Meaning search only", "Embeddings: finds the same idea in other words."],
  keyword: ["Keyword search only", "BM25: finds the same words."],
  merged: ["Meaning and keywords merged", "Reciprocal rank fusion, before reranking."],
  locked: ["Old design: router decides", "Only the chosen specialists' documents are searched. If the router is wrong, the answer is lost."],
};
const TRY = ["Who is exempt from being regarded as carrying on broker-dealer services?", "What is the main benefit of purchasing an already established company?",
  "When is the first annual general meeting due, and what is the punishment for unauthorized access to data?", "Trademark kitne saal chalta hai?"];

export function LabPage() {
  const [q, setQ] = useState("");
  const [d, setD] = useState<Lab | null>(null);
  const [other, setOther] = useState("locked");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const run = async (text: string) => {
    text = text.trim();
    if (text.length < 2 || busy) return;
    setQ(text); setBusy(true); setErr("");
    try { setD(await api.get<Lab>(`/api/lab?q=${encodeURIComponent(text)}`)); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const rows = (k: string) => d?.methods.find((m) => m.key === k)?.rows ?? [];
  const finalIds = new Set(rows("final").map((r) => r.idx));
  const shared = rows(other).filter((r) => finalIds.has(r.idx)).length;

  return (
    <div className="page">
      <h1>RAG lab</h1>
      <p className="muted">See how one question travels through the search, step by step, and what other methods would have found. No AI is called and nothing is saved.</p>
      <form className="card lab-ask" onSubmit={(e) => { e.preventDefault(); run(q); }}>
        <input dir="auto" value={q} maxLength={1000} onChange={(e) => setQ(e.target.value)} placeholder="Type a question to inspect" aria-label="Type a question to inspect" />
        <button className="btn" disabled={busy || q.trim().length < 2}>{busy ? <Spinner /> : <Icon name="search" size={16} />} Inspect</button>
      </form>
      {!d && !busy && <div className="examples" style={{ marginTop: 12 }}>{TRY.map((x) => <button key={x} className="example" data-no-translate onClick={() => run(x)}>{x}</button>)}</div>}
      {err && <div className="err" style={{ marginTop: 12 }}>{err}</div>}
      {d && (
        <>
          <div className="lab-steps">
            <Step n={1} title="Kind of message"><b>{t(d.kind.label)}</b>{d.kind.route !== "in_scope" && <p className="muted small">In the app this message gets an instant reply and is not searched.</p>}</Step>
            <Step n={2} title="Split into questions">{d.parts.length > 1 ? <ol data-no-translate>{d.parts.map((p) => <li key={p}>{p}</li>)}</ol> : <span className="muted">One question</span>}</Step>
            <Step n={3} title="Words added to the search"><span className={d.expanded ? "" : "muted"} data-no-translate={d.expanded ? true : undefined}>{d.expanded ? d.expanded.slice(d.question.length).trim() || d.expanded : "None needed"}</span></Step>
            <Step n={4} title="Router's suggestion">
              {d.router.slice(0, 3).map((r) => <div key={r.key} className="lab-route"><span className={r.chosen ? "" : "muted"}>{t(r.name)}</span><Bar value={r.score} /><span className="small">{r.score.toFixed(2)}</span></div>)}
            </Step>
            <Step n={5} title="Agents chosen by the evidence"><b>{d.team.map((x) => t(x)).join(", ") || t("None")}</b></Step>
            <Step n={6} title="Evidence gate"><b className={d.enough ? "ok" : "bad"}>{d.enough ? "Enough evidence to answer" : "Too weak: search again, then say not found"}</b>
              <p className="muted small">{t("Best score {a}, needed {b}", { a: Math.max(...rows("final").map((r) => r.score), -99).toFixed(1), b: d.threshold })}</p></Step>
          </div>
          <div className="lab-compare">
            <div>
              <h2>{METHOD.final[0]}</h2><p className="muted small">{METHOD.final[1]}</p>
              {rows("final").map((r, i) => <Passage key={r.idx} r={r} n={i + 1} final />)}
            </div>
            <div>
              <div className="tabs lab-tabs">{["locked", "meaning", "keyword", "merged"].map((k) => <button key={k} className={`tab ${other === k ? "on" : ""}`} onClick={() => setOther(k)}>{METHOD[k][0]}</button>)}</div>
              <p className="muted small">{METHOD[other][1]} <b>{t("{a} of {b} passages are the same.", { a: shared, b: rows(other).length })}</b></p>
              {rows(other).map((r, i) => <Passage key={r.idx} r={r} n={i + 1} same={finalIds.has(r.idx)} />)}
              {rows(other).length === 0 && <p className="muted small">Nothing found with this method.</p>}
            </div>
          </div>
          <p className="muted small">{t("Time")}: {Object.entries(d.timings).map(([k, v]) => `${k.replace("_", " ")} ${Math.round(v)} ms`).join(" · ")}</p>
        </>
      )}
    </div>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return <div className="card lab-step"><div className="muted small"><span className="lab-n">{n}</span> <span>{title}</span></div><div className="lab-body">{children}</div></div>;
}

function Passage({ r, n, same, final }: { r: Row; n: number; same?: boolean; final?: boolean }) {
  return (
    <div className={`src ${same || final ? "used" : ""}`} style={{ marginTop: 10 }}>
      <div className="row"><span className="cite" style={{ cursor: "default" }}>{n}</span><b className="small" data-no-translate>{r.title}</b><DomainChip domain={r.domain} />
        <span className="spacer" />
        {final && !!r.from && r.from !== n && <span className="chip" title="Place in the meaning search before the reranker read it">{t(r.from > n ? "up from {n}" : "down from {n}", { n: r.from })}</span>}
      </div>
      <div className="muted small" style={{ marginTop: 4 }}><span data-no-translate>{r.section}</span>{r.section && " · "}{t("page {n}", { n: r.pages[0] })} · {t("score {n}", { n: r.score })}</div>
      <div className="src-text" data-no-translate>{r.text}</div>
    </div>
  );
}
