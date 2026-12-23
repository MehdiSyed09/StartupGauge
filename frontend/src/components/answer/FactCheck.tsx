import { t } from "../../lib/i18n";
import type { AnswerResult } from "../../types";
import { Bar } from "../ui";

/** Every sentence of the answer, and whether its source backs it. */
export function FactCheck({ r, tech }: { r: AnswerResult; tech: boolean }) {
  const v = r.why.verification;
  return (
    <div>
      <div className="grid g3" style={{ marginBottom: 12 }}>
        <div><div className="small muted">Sentences backed by a source</div><b>{Math.round((v.support_ratio ?? 0) * 100)}%</b><Bar value={v.support_ratio ?? 0} /></div>
        <div><div className="small muted">Sentences with a citation</div><b>{Math.round((v.citation_coverage ?? 0) * 100)}%</b><Bar value={v.citation_coverage ?? 0} /></div>
        <div><div className="small muted">Numbers found in sources</div><b className={v.numbers_ok === false ? "bad" : "ok"}>{v.numbers_ok === false ? "Mismatch" : "All match"}</b></div>
      </div>
      {r.repaired && <p className="small">{t("The first draft had sentences the sources did not support, so they were corrected before you saw the answer.")}</p>}
      {tech && <p className="muted small">Method: {v.method ?? "not recorded"}{r.why.judge ? ` (judge: ${r.why.judge})` : ""}</p>}
      <div className="table-scroll">
        <table>
          <thead><tr><th style={{ width: 28 }}></th><th>Sentence</th><th style={{ width: 120 }}>Evidence</th></tr></thead>
          <tbody>
            {(v.sentences ?? []).map((s, i) => (
              <tr key={i}>
                <td className={s.supported ? "ok" : "bad"}>{s.supported ? "Yes" : "No"}</td>
                <td dir="auto">
                  {s.sentence}
                  {!!s.unverified_numbers?.length && <div className="bad small">Number not found in the cited source: {s.unverified_numbers.join(", ")}</div>}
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
    </div>
  );
}
