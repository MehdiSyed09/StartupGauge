import { useEffect, useState } from "react";
import { api } from "../api";
import { Spinner } from "../components/ui";
import { formatDate } from "../lib/format.js";

interface Table { caption: string; columns: string[]; rows: (string | number | null)[][] }
interface Experiment {
  title: string; question: string; method: string; conclusion: string; created_at: string;
  tables: Table[]; notes?: string[]; order?: number;
}

function downloadCsv(name: string, t: Table) {
  const q = (v: string | number | null) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const body = [t.columns, ...t.rows].map((r) => r.map(q).join(",")).join("\r\n");
  // the BOM makes Excel read Urdu text correctly
  const url = URL.createObjectURL(new Blob(["\ufeff" + body], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name}.csv`.replace(/[^a-z0-9_.-]+/gi, "_");
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function cell(v: string | number | null) {
  if (v === null || v === undefined) return "n/a";
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString() : v.toFixed(3);
  return v;
}

export function ExperimentsPage() {
  const [data, setData] = useState<Record<string, Experiment> | null>(null);
  const [open, setOpen] = useState<string>("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.get<Record<string, Experiment>>("/api/experiments").then((d) => {
      setData(d);
      const first = Object.entries(d).sort((a, b) => (a[1].order ?? 99) - (b[1].order ?? 99))[0];
      if (first) setOpen(first[0]);
    }).catch((e) => setErr(e.message));
  }, []);

  if (err) return <div className="page"><div className="err">{err}</div></div>;
  if (!data) return <div className="page"><Spinner /></div>;
  const list = Object.entries(data).sort((a, b) => (a[1].order ?? 99) - (b[1].order ?? 99));
  const e = data[open];

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Experiments</h1><p>Each comparison was run on this knowledge base; "How" says which questions were used. Every table can be downloaded as CSV for Excel, and Export_Results.bat saves all of them to eval\results_csv.</p></div>
      </div>
      {list.length === 0 ? <div className="card">No experiment results yet. Run Run_Experiments.bat once.</div> : (
        <div className="settings-grid">
          <div className="side-tabs">
            {list.map(([k, x]) => <button key={k} className={open === k ? "on" : ""} onClick={() => setOpen(k)}>{x.title}</button>)}
          </div>
          {e && (
            <div className="card">
              <h2>{e.title}</h2>
              {e.created_at && <p className="muted small">Run on {formatDate(e.created_at)}</p>}
              <h3>What we tested</h3><p>{e.question}</p>
              <h3>How</h3><p>{e.method}</p>
              <div className="okbox" style={{ margin: "14px 0" }}><b>Result: </b>{e.conclusion}</div>
              {e.tables.map((t) => (
                <div key={t.caption} style={{ marginTop: 16, overflowX: "auto" }}>
                  <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <h3 style={{ margin: 0 }}>{t.caption}</h3>
                    <button className="btn ghost sm" onClick={() => downloadCsv(`${e.title} - ${t.caption}`, t)}>Download CSV</button>
                  </div>
                  <table>
                    <thead><tr>{t.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                    <tbody>{t.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{cell(v)}</td>)}</tr>)}</tbody>
                  </table>
                </div>
              ))}
              {e.notes && e.notes.length > 0 && (
                <><h3 style={{ marginTop: 16 }}>Notes</h3><ul className="small">{e.notes.map((n) => <li key={n}>{n}</li>)}</ul></>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
