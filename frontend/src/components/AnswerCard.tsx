import { useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import type { AnswerResult } from "../types";
import { plural } from "../lib/format.js";
import { t as tr } from "../lib/i18n";
import { Markdown } from "./Markdown";
import { Bar, ConfidenceBadge, DomainChip, Icon } from "./ui";

type Tab = "sources" | "check" | "agents" | "pipeline";

// tech: scores, ranks, routing and the pipeline are for the super admin (the technical people who tune the system);
// a startup owner, an organization admin and a team member see the reasoning, the sources and the fact check in plain words.
export function AnswerCard({ r, admin = false, tech = false, onAsk }: { r: AnswerResult; admin?: boolean; tech?: boolean; onAsk?: (q: string) => void }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("sources");
  const [flash, setFlash] = useState<number | null>(null);
  const [fb, setFb] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const srcRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const showSource = (n: number) => {
    setOpen(true);
    setTab("sources");
    setFlash(n);
    setTimeout(() => srcRefs.current[n]?.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
    setTimeout(() => setFlash(null), 1300);
  };

  const sendFeedback = async (v: number) => {
    if (!r.log_id) return;
    setFb(v);
    try { await api.post("/api/feedback", { log_id: r.log_id, value: v }); } catch { setFb(null); }
  };

  // the answer with its sources written out, for pasting into a document or saving
  const asText = () => {
    const used = r.sources.filter((s) => s.used);
    return `${r.question}\n\n${r.answer.replace(/\*\*/g, "").replace(/^#+\s*/gm, "")}\n\nSources\n${used.map((s) =>
      `[${s.n}] ${s.title}${s.section ? `, ${s.section}` : ""}, page ${s.page_start}${s.page_end !== s.page_start ? ` to ${s.page_end}` : ""}`).join("\n")}\n\nStartupGauge gives guidance, not legal advice.`;
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(asText()); setCopied(true); setTimeout(() => setCopied(false), 1800); } catch { /* the browser refused */ }
  };
  const save = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\ufeff" + asText()], { type: "text/plain;charset=utf-8" }));
    a.download = "StartupGauge report.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };

  const ver = r.why.verification;
  const providerLabel = r.route && r.route !== "in_scope" ? "Instant reply, no search" : r.provider === "offline" || r.provider === "none" ? "Offline extract"
    : `${r.provider === "gemini" ? "Gemini" : r.provider === "groq" ? "Groq" : r.provider === "ollama" ? "Local Qwen" : r.provider}${r.model ? `, ${r.model}` : ""}`;

  return (
    <div className="card answer">
      <div className="answer-head">
        {r.agents.map((a) => <DomainChip key={a.key} domain={a.key} label={a.name} />)}
        <ConfidenceBadge label={r.confidence_label} value={r.confidence} />
        {r.research && <span className="chip"><Icon name="layers" size={13} /> {tr("Deep research")}</span>}
        <span className="spacer" />
        {r.cached && <span className="chip" title="This question was answered before; the saved answer was reused">answered before</span>}
        {admin && r.test_set_match && (
          <span className="chip" title={`Matches test question ${r.test_set_match.gold_id}: ${r.test_set_match.gold_question}`}>
            test set {r.test_set_match.gold_id} · {Math.round(r.test_set_match.key_fact_score * 100)}% key facts
          </span>
        )}
        <span className="chip">{providerLabel}</span>
      </div>
      <div className="answer-body" dir="auto">
        {r.degraded && (
          <div className="warn" style={{ marginBottom: 12 }}>
            The AI writer could not be reached (internet or API limit), so this answer is exact text from the documents.
            It switches back automatically when a connection works.
          </div>
        )}
        {!!r.withheld && !r.not_found && (
          <div className="warn" style={{ marginBottom: 12 }}>
            {tr(r.withheld === 1 ? "1 sentence was left out because a number in it did not match the cited document."
              : "{n} sentences were left out because numbers in them did not match the cited documents.", { n: r.withheld })}{" "}
            <button type="button" className="linkish" onClick={() => { setOpen(true); setTab("check"); }}>{tr("See the fact check")}</button>
          </div>
        )}
        {r.research && !r.not_found && (
          <p className="muted small" style={{ marginBottom: 10 }}>
            {tr("{a} of {b} planned questions answered from the documents.", { a: r.research.sections.length, b: r.research.plan.length })}
            {r.research.planned_by === "rules" && <> {tr("No AI model was available, so the plan uses general founder questions.")}</>}
          </p>
        )}
        <Markdown text={r.answer} onCite={showSource} />
        {r.research && r.research.sections.length > 1 && (
          <div className="res-sections">{r.research.sections.map((x) => (
            <div key={x.question}><ConfidenceBadge label={x.label} value={x.confidence} /> <span dir="auto">{x.question}</span></div>))}</div>
        )}
        {!!r.suggestions?.length && (
          <div className="route-suggest">
            <div className="muted small">{r.language === "ur" ? "آپ یہ پوچھ سکتے ہیں:" : "You can ask, for example:"}</div>
            <div className="examples">
              {r.suggestions.map((q) => (
                <button key={q} className="example" disabled={!onAsk} onClick={() => onAsk?.(q)}>{q}</button>
              ))}
            </div>
          </div>
        )}
        {!r.not_found && (r.why.summary || r.personalised) && (
          <div className="reason-line">
            <b>Why:</b> {r.why.summary}{r.personalised ? " Tailored to your startup profile." : ""}
          </div>
        )}
      </div>
      <div className="answer-foot">
        <button className="btn ghost sm" onClick={() => setOpen(!open)}>{open ? "Hide" : "Why this answer?"}</button>
        <span className="muted small">{(r.timings.total_ms / 1000).toFixed(1)} s · {plural(r.sources.filter((s) => s.used).length, "source")} used</span>
        <span className="spacer" />
        {!r.not_found && r.sources.length > 0 && <button className="btn ghost sm" onClick={copy} title="Copy the answer with its sources"><Icon name={copied ? "check" : "copy"} size={15} /> {copied ? "Copied" : "Copy"}</button>}
        {r.research && !r.not_found && <button className="btn ghost sm" onClick={save}><Icon name="download" size={15} /> Save report</button>}
        {r.log_id && (
          <>
            <span className="muted small">Helpful?</span>
            <button className="btn ghost sm" disabled={fb !== null} style={fb === 1 ? { color: "var(--teal)", borderColor: "var(--teal)" } : {}} aria-label="Helpful" onClick={() => sendFeedback(1)}><Icon name="up" size={15} /></button>
            <button className="btn ghost sm" disabled={fb !== null} style={fb === -1 ? { color: "var(--red)", borderColor: "var(--red)" } : {}} aria-label="Not helpful" onClick={() => sendFeedback(-1)}><Icon name="down" size={15} /></button>
          </>
        )}
      </div>

      {!!r.related?.length && onAsk && (
        <div className="related">
          <div className="muted small">{tr("Ask next")}</div>
          <div className="examples">{r.related.map((q) => <button key={q} className="example" dir="auto" onClick={() => onAsk(q)}>{q}</button>)}</div>
        </div>
      )}

      {open && (
        <div className="why">
          {((r.steps?.length ?? 0) > 1 || (r.parts?.length ?? 0) > 1) && (
            <p className="small" style={{ marginBottom: 10 }}>
              {(r.parts?.length ?? 0) > 1 && <>{tr("Your message had {n} questions, so each one was searched on its own.", { n: r.parts!.length })} </>}
              {(r.steps?.length ?? 0) > 1 && <>{tr(r.steps!.includes("reworded") ? "The first search found only weak evidence, so it was repeated in other words."
                : "The first search found only weak evidence, so the keyword search was added.")}</>}
            </p>
          )}
          {(r.why.summary || r.why.routing?.reason) && (
            <p className="small" style={{ marginBottom: 12 }}>
              {r.why.summary && <><b>Reasoning:</b> {r.why.summary} </>}
              {tech && r.why.routing?.query_route && <><br /><b>Query route:</b> {r.why.routing.query_route.label} ({r.why.routing.query_route.reason})</>}
              {!tech || (r.why.routing?.reason && r.route !== undefined && r.route !== "in_scope") ? null : r.why.routing?.reason && <><br /><b>Agent routing:</b> {r.why.routing.reason}{r.why.routing.fallback ? ` (${r.why.routing.fallback})` : ""}</>}
            </p>
          )}
          <div className="tabs">
            {((tech ? ["sources", "check", "agents", "pipeline"] : ["sources", "check"]) as Tab[]).map((t) => (
              <button key={t} className={`tab ${tab === t ? "on" : ""}`} onClick={() => setTab(t)}>
                {{ sources: `Sources (${r.sources.length})`, check: "Fact check", agents: "Agents", pipeline: "Pipeline" }[t]}
              </button>
            ))}
          </div>

          {tab === "sources" && (
            <div className="grid">
              {r.sources.length === 0 && <p className="muted small">No passage was relevant enough to answer from.</p>}
              {r.sources.map((s) => (
                <div key={s.n} ref={(el) => { srcRefs.current[s.n] = el; }} className={`src ${s.used ? "used" : ""} ${flash === s.n ? "flash" : ""}`}>
                  <div className="row">
                    <span className="cite" style={{ cursor: "default" }}>{s.n}</span>
                    {s.file_id ? <a className="small" style={{ fontWeight: 700 }} href={`/api/workspace/files/${s.file_id}/download`} data-no-translate>{s.title}</a>
                      : <b className="small">{s.title}</b>}
                    <DomainChip domain={s.domain} />
                    {s.kind_label && s.kind !== "org" && <span className="chip kind">{tr(s.kind_label)}</span>}
                    <span className="spacer" />
                    {s.used && s.weight ? <span className="chip" title="Share of the evidence: how relevant the passage is, times how authoritative the document is">{tr("weight {n}%", { n: Math.round(s.weight * 100) })}</span>
                      : s.used && <span className="chip">cited</span>}
                  </div>
                  <div className="muted small" style={{ marginTop: 4 }}>
                    {s.section && <>{s.section} · </>}page {s.page_start}{s.page_end !== s.page_start ? `–${s.page_end}` : ""}
                    {s.context_pages && <> · {tr("read together with the text around it")}</>}
                    {tech && <>{" · "}relevance {s.rerank.toFixed(1)}
                    {" · "}meaning rank {s.dense_rank ?? "none"} · keyword rank {s.bm25_rank ?? "none"}</>}
                  </div>
                  <div className="src-text">{marked(s.text, s.spans)}</div>
                </div>
              ))}
            </div>
          )}

          {tab === "check" && (
            <div>
              <div className="grid g3" style={{ marginBottom: 12 }}>
                <div><div className="small muted">Sentences backed by a source</div><b>{Math.round((ver.support_ratio ?? 0) * 100)}%</b><Bar value={ver.support_ratio ?? 0} /></div>
                <div><div className="small muted">Sentences with a citation</div><b>{Math.round((ver.citation_coverage ?? 0) * 100)}%</b><Bar value={ver.citation_coverage ?? 0} /></div>
                <div><div className="small muted">Numbers found in sources</div><b className={ver.numbers_ok === false ? "bad" : "ok"}>{ver.numbers_ok === false ? "Mismatch" : "All match"}</b></div>
              </div>
              {tech && <p className="muted small">Method: {ver.method ?? "not recorded"}{r.why.judge ? ` (judge: ${r.why.judge})` : ""}</p>}
              <table>
                <thead><tr><th style={{ width: 28 }}></th><th>Sentence</th><th style={{ width: 120 }}>Evidence</th></tr></thead>
                <tbody>
                  {(ver.sentences ?? []).map((s, i) => (
                    <tr key={i}>
                      <td className={s.supported ? "ok" : "bad"}>{s.supported ? "Yes" : "No"}</td>
                      <td>
                        {s.sentence}
                        {s.unverified_numbers && s.unverified_numbers.length > 0 && (
                          <div className="bad small">Number not found in the cited source: {s.unverified_numbers.join(", ")}</div>
                        )}
                        {s.llm_note && <div className="muted small">Judge: {s.llm_note}</div>}
                      </td>
                      <td className="small muted">
                        {s.meta ? "statement about the documents" : <>
                          {s.citations.length ? `cites [${s.citations.join("][")}]` : "no citation"}
                          {tech && s.score !== null && <><br />match {s.score}</>}
                        </>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === "agents" && (
            <table>
              <thead><tr><th>Agent</th><th>Intent match</th><th>Evidence in documents</th><th>Combined</th></tr></thead>
              <tbody>
                {Object.entries(r.why.routing?.scores ?? {}).map(([k, s]) => (
                  <tr key={k} style={r.why.routing.agents.includes(k) ? { background: "var(--mint-2)" } : {}}>
                    <td><DomainChip domain={k} /> {r.why.routing.agents.includes(k) && <b className="small ok"> consulted</b>}</td>
                    <td style={{ width: 150 }}>{s.intent.toFixed(2)}<Bar value={s.intent} /></td>
                    <td style={{ width: 150 }}>{Math.round(s.evidence * 100)}%<Bar value={s.evidence} /></td>
                    <td style={{ width: 150 }}>{s.combined.toFixed(2)}<Bar value={s.combined} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {tab === "pipeline" && (
            <div className="grid g2">
              <div>
                <h3>Time per stage</h3>
                <table><tbody>
                  {Object.entries(r.timings).map(([k, v]) => <tr key={k}><td>{k.replace("_ms", "").replace(/_/g, " ")}</td><td>{v} ms</td></tr>)}
                </tbody></table>
              </div>
              <div>
                <h3>AI model attempts</h3>
                {r.why.llm_events.length === 0 && <p className="muted small">No AI model was called (offline mode or no evidence).</p>}
                <table><tbody>
                  {r.why.llm_events.map((e, i) => (
                    <tr key={i}>
                      <td className={e.status === "ok" ? "ok" : e.status === "skipped" ? "muted" : "bad"}>{e.status}</td>
                      <td className="small">{e.role ? `${e.role}: ` : ""}{e.provider}{e.model ? ` · ${e.model}` : ""}<br /><span className="muted">{e.error ?? e.reason ?? ""}</span></td>
                      <td className="small muted">{e.ms !== undefined ? `${e.ms} ms` : ""}</td>
                    </tr>
                  ))}
                </tbody></table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** The source text with the sentences the answer came from highlighted. */
function marked(text: string, spans?: number[][]) {
  if (!spans?.length) return text;
  const out: ReactNode[] = [];
  let at = 0;
  for (const [a, b] of spans) {
    if (a < at) continue;
    out.push(text.slice(at, a), <mark key={a}>{text.slice(a, b)}</mark>);
    at = b;
  }
  out.push(text.slice(at));
  return out;
}
