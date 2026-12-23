import { useRef, useState } from "react";
import { api } from "../../api";
import { t } from "../../lib/i18n";
import type { AnswerResult } from "../../types";
import { Markdown } from "../Markdown";
import { ConfidenceBadge, DomainChip, Icon } from "../ui";
import { FactCheck } from "./FactCheck";
import { Closest, SourceDetail, SourceList, pages } from "./Sources";
import { AgentScores, Pipeline } from "./Technical";

type Tab = "sources" | "check" | "agents" | "pipeline";
const PROVIDER: Record<string, string> = { gemini: "Gemini", groq: "Groq", ollama: "Local Qwen", offline: "Offline extract", none: "Offline extract" };

/** The answer first, then what each citation stands for. Everything else opens on request.
 *  tech: scores, ranks, routing and timings, for the super admin who tunes the system. */
export function AnswerCard({ r, admin = false, tech = false, onAsk, onResearch }:
  { r: AnswerResult; admin?: boolean; tech?: boolean; onAsk?: (q: string) => void; onResearch?: (q: string) => void }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("sources");
  const [flash, setFlash] = useState<number | null>(null);
  const [vote, setVote] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const refs = useRef<Record<number, HTMLDivElement | null>>({});
  const used = r.sources.filter((s) => s.used);
  const answered = !r.not_found;
  const searched = !r.route || r.route === "in_scope";

  const show = (which: Tab) => { setOpen(true); setTab(which); };
  const showSource = (n: number) => {
    show("sources");
    setFlash(n);
    setTimeout(() => refs.current[n]?.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
    setTimeout(() => setFlash(null), 1300);
  };
  const sendVote = async (v: number) => {
    if (!r.log_id) return;
    setVote(v);
    try { await api.post("/api/feedback", { log_id: r.log_id, value: v }); } catch { setVote(null); }
  };

  // the answer with its sources written out, for pasting into a document or saving
  const asText = () => `${r.question}\n\n${r.answer.replace(/\*\*/g, "").replace(/^#+\s*/gm, "")}\n\nSources\n${used.map((s) =>
    `[${s.n}] ${s.title}${s.section ? `, ${s.section}` : ""}, page ${pages(s)}`).join("\n")}\n\nStartupGauge gives guidance, not legal advice.`;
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

  return (
    <article className="card answer">
      <header className="answer-head">
        <ConfidenceBadge label={r.confidence_label} value={r.confidence} />
        {r.agents.map((a) => <DomainChip key={a.key} domain={a.key} label={a.name} soft />)}
        {r.research && <span className="chip"><Icon name="layers" size={13} /> {t("Deep research")}</span>}
        {r.personalised && answered && searched && <span className="chip">{t("For your startup")}</span>}
        <span className="spacer" />
        {tech && r.cached && <span className="chip" title="This question was answered before; the saved answer was reused">answered before</span>}
        {admin && r.test_set_match && <span className="chip" title={`Matches test question ${r.test_set_match.gold_id}: ${r.test_set_match.gold_question}`}>
          test set {r.test_set_match.gold_id} · {Math.round(r.test_set_match.key_fact_score * 100)}% key facts</span>}
        {tech && <span className="chip">{searched ? `${PROVIDER[r.provider] ?? r.provider}${r.model && r.provider !== "offline" ? `, ${r.model}` : ""}` : "Instant reply, no search"} · {(r.timings.total_ms / 1000).toFixed(1)} s</span>}
      </header>

      <div className="answer-body" dir="auto">
        {r.degraded && <div className="warn">{t("The AI writer could not be reached (internet or API limit), so this answer is exact text from the documents. It switches back by itself when the connection works.")}</div>}
        {!!r.withheld && answered && (
          <div className="warn">
            {t(r.withheld === 1 ? "1 sentence was left out because a number in it did not match the cited document."
              : "{n} sentences were left out because numbers in them did not match the cited documents.", { n: r.withheld })}{" "}
            <button type="button" className="linkish" onClick={() => show("check")}>{t("See the fact check")}</button>
          </div>
        )}
        {r.research && answered && (
          <p className="muted small">
            {t("{a} of {b} planned questions answered from the documents.", { a: r.research.sections.length, b: r.research.plan.length })}
            {r.research.planned_by === "rules" && <> {t("No AI model was available, so the plan uses general founder questions.")}</>}
          </p>
        )}
        <Markdown text={r.answer} onCite={showSource} />
        {!!r.calculations?.length && (
          <div className="sums"><Icon name="coin" size={15} />{r.calculations.map((c) => <span key={c.expression} dir="ltr">{c.expression.replace(/\*/g, "×")} = <b>{c.result}</b></span>)}</div>
        )}
        {r.research && r.research.sections.length > 1 && (
          <div className="res-sections">{r.research.sections.map((x) => (
            <div key={x.question}><ConfidenceBadge label={x.label} value={x.confidence} /> <span dir="auto">{x.question}</span></div>))}</div>
        )}
      </div>

      {r.clarify && onAsk && (
        <div className="ask-more">
          <div className="small"><b>{t("One detail would make this more exact:")}</b> <span dir="auto">{r.clarify.question}</span></div>
          <div className="examples">{r.clarify.options.map((o) => <button key={o} className="example" dir="auto" onClick={() => onAsk(`${r.question} (${o})`)}>{o}</button>)}</div>
        </div>
      )}
      {r.broad && onResearch && (
        <div className="ask-more offer">
          <span className="small">{t("This is a broad question. Deep research looks into each part of it on its own and writes a report.")}</span>
          <button className="btn ghost sm" onClick={() => onResearch(r.question)}><Icon name="layers" size={15} /> {t("Research this")}</button>
        </div>
      )}
      {answered && <SourceList sources={used} onOpen={showSource} />}
      {!answered && !!r.closest?.length && <Closest places={r.closest} />}
      {!!r.suggestions?.length && (
        <div className="ask-more">
          <div className="muted small">{t("You can ask, for example:")}</div>
          <div className="examples">{r.suggestions.map((q) => <button key={q} className="example" disabled={!onAsk} onClick={() => onAsk?.(q)}>{q}</button>)}</div>
        </div>
      )}

      <footer className="answer-foot">
        {searched && <button className="btn ghost sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? t("Hide details") : t("Why this answer?")}</button>}
        {answered && used.length > 0 && <button className="btn ghost sm" onClick={copy} title="Copy the answer with its sources"><Icon name={copied ? "check" : "copy"} size={15} /> {t(copied ? "Copied" : "Copy")}</button>}
        {r.research && answered && <button className="btn ghost sm" onClick={save}><Icon name="download" size={15} /> {t("Save report")}</button>}
        <span className="spacer" />
        {r.log_id && searched && (
          <span className="vote">
            <span className="muted small">{t(vote === null ? "Was this helpful?" : "Thank you")}</span>
            {([[1, "up", "Helpful"], [-1, "down", "Not helpful"]] as const).map(([v, icon, label]) => (
              <button key={v} className={`btn ghost sm ${vote === v ? (v > 0 ? "ok" : "bad") : ""}`} disabled={vote !== null} aria-label={label} title={label} onClick={() => sendVote(v)}><Icon name={icon} size={15} /></button>
            ))}
          </span>
        )}
      </footer>

      {open && (
        <section className="why">
          {(r.steps?.includes("section") || (r.steps?.length ?? 0) > 1 || (r.parts?.length ?? 0) > 1) && (
            <p className="small">
              {(r.parts?.length ?? 0) > 1 && <>{t("Your message had {n} questions, so each one was searched on its own.", { n: r.parts!.length })} </>}
              {r.steps?.includes("section") && <>{t("You named a section, so it was opened directly in the law.")} </>}
              {r.steps?.includes("reworded") && <>{t("The first search found only weak evidence, so it was repeated in other words.")} </>}
              {r.steps?.includes("keywords") && <>{t("The first search found only weak evidence, so the keyword search was added.")}</>}
            </p>
          )}
          {r.why.summary && <p className="small"><b>{t("Reasoning:")}</b> <span dir="auto">{r.why.summary}</span></p>}
          <div className="tabs" role="tablist">
            {((tech ? ["sources", "check", "agents", "pipeline"] : ["sources", "check"]) as Tab[]).map((k) => (
              <button key={k} role="tab" aria-selected={tab === k} className={`tab ${tab === k ? "on" : ""}`} onClick={() => setTab(k)}>
                {{ sources: t("Sources ({n})", { n: r.sources.length }), check: t("Fact check"), agents: "Agents", pipeline: "Pipeline" }[k]}
              </button>
            ))}
          </div>
          {tab === "sources" && (
            <div className="grid">
              {r.sources.length === 0 && <p className="muted small">No passage was relevant enough to answer from.</p>}
              {r.sources.map((s) => <SourceDetail key={s.n} ref={(el) => { refs.current[s.n] = el; }} s={s} flash={flash === s.n} tech={tech} />)}
            </div>
          )}
          {tab === "check" && <FactCheck r={r} tech={tech} />}
          {tab === "agents" && <AgentScores r={r} />}
          {tab === "pipeline" && <Pipeline r={r} />}
        </section>
      )}

      {!!r.related?.length && onAsk && (
        <div className="ask-more related">
          <div className="muted small">{t("Ask next")}</div>
          <div className="examples">{r.related.map((q) => <button key={q} className="example" dir="auto" onClick={() => onAsk(q)}>{q}</button>)}</div>
        </div>
      )}
    </article>
  );
}
