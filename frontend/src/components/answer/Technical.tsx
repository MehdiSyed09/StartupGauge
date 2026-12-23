import type { AnswerResult } from "../../types";
import { Bar, DomainChip } from "../ui";

/** Super admin only: how the router scored each agent. */
export function AgentScores({ r }: { r: AnswerResult }) {
  const chosen = r.why.routing?.agents ?? [];
  return (
    <div className="table-scroll">
      {r.why.routing?.query_route && <p className="small"><b>Query route:</b> {r.why.routing.query_route.label} ({r.why.routing.query_route.reason})</p>}
      {r.why.routing?.reason && <p className="small"><b>Agent routing:</b> {r.why.routing.reason}{r.why.routing.fallback ? ` (${r.why.routing.fallback})` : ""}</p>}
      <table>
        <thead><tr><th>Agent</th><th>Intent match</th><th>Evidence in documents</th><th>Combined</th></tr></thead>
        <tbody>
          {Object.entries(r.why.routing?.scores ?? {}).map(([k, s]) => (
            <tr key={k} style={chosen.includes(k) ? { background: "var(--mint-2)" } : {}}>
              <td><DomainChip domain={k} /> {chosen.includes(k) && <b className="small ok"> consulted</b>}</td>
              <td style={{ width: 150 }}>{s.intent.toFixed(2)}<Bar value={s.intent} /></td>
              <td style={{ width: 150 }}>{Math.round(s.evidence * 100)}%<Bar value={s.evidence} /></td>
              <td style={{ width: 150 }}>{s.combined.toFixed(2)}<Bar value={s.combined} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Super admin only: time per stage, and every AI call that was tried. */
export function Pipeline({ r }: { r: AnswerResult }) {
  return (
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
  );
}
