import { useEffect, useState } from "react";
import { api } from "../api";
import { DomainChip, DOMAIN_LABEL, Icon, Spinner } from "../components/ui";
import { formatDate } from "../lib/format.js";
import type { Agent, DocumentRow } from "../types";

interface VersionRow { version: number; content_hash: string; added_by: string; added_at: string; note: string; pages: number; n_chunks: number; status: string }

export function KnowledgePage() {
  const [docs, setDocs] = useState<DocumentRow[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [filter, setFilter] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [domain, setDomain] = useState("legal");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [note, setNote] = useState("");
  const [replaceId, setReplaceId] = useState("");
  const [versions, setVersions] = useState<{ doc: DocumentRow; rows: VersionRow[] } | null>(null);

  const load = () => {
    api.get<DocumentRow[]>("/api/documents").then(setDocs).catch(() => {});
    api.get<Agent[]>("/api/agents").then(setAgents).catch(() => {});
  };
  useEffect(load, []);

  const upload = async () => {
    if (!file || !title.trim()) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", title.trim());
    fd.append("domain", domain);
    fd.append("note", note);
    if (replaceId) fd.append("replace_id", replaceId);
    setUploading(true);
    setMsg(null);
    try {
      const r = await api.post<{ doc_id: string; pages: number; chunks: number; version: number; warning?: string | null }>("/api/documents", fd);
      setMsg({ ok: true, text: `${r.version > 1 ? `Version ${r.version} of` : "Added"} "${title}": ${r.pages} pages, ${r.chunks} passages. It is searchable now.`
        + (r.warning ? " Warning: the file contains instruction-like text, it was marked for review." : "") });
      setFile(null); setTitle(""); setNote(""); setReplaceId("");
      load();
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setUploading(false);
    }
  };

  const remove = async (d: DocumentRow) => {
    if (!window.confirm(`Remove "${d.title}" from the knowledge base?`)) return;
    try { await api.del(`/api/documents/${d.doc_id}`); setMsg({ ok: true, text: `Removed "${d.title}". Its passages are switched off and the file is archived.` }); load(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const showVersions = async (d: DocumentRow) => setVersions({ doc: d, rows: await api.get<VersionRow[]>(`/api/documents/${d.doc_id}/versions`) });
  const startReplace = (d: DocumentRow) => { setReplaceId(d.doc_id); setTitle(d.title); setDomain(d.domain); window.scrollTo({ top: 0, behavior: "smooth" }); };

  const shown = docs.filter((d) => !filter || d.domain === filter);
  const totalPages = docs.reduce((a, d) => a + d.pages, 0);
  const totalChunks = docs.reduce((a, d) => a + d.n_chunks, 0);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Knowledge base</h1>
          <p>{docs.length} documents, {totalPages.toLocaleString()} pages, {totalChunks.toLocaleString()} searchable passages. Only admins can add, update or remove documents; every change is versioned and written to the audit log.</p>
        </div>
      </div>

      <h2>Specialist agents</h2>
      <div className="grid g3" style={{ marginBottom: 24 }}>
        {agents.map((a) => (
          <div key={a.key} className="card" style={{ cursor: "pointer", outline: filter === a.key ? "2px solid var(--teal)" : "none" }}
            onClick={() => setFilter(filter === a.key ? "" : a.key)}>
            <div className="row" style={{ marginBottom: 8 }}><DomainChip domain={a.key} label={a.name} /></div>
            <p className="small muted" style={{ marginBottom: 8 }}>{a.covers}</p>
            <b className="small">{a.documents} documents, {a.passages.toLocaleString()} passages, own search index</b>
          </div>
        ))}
      </div>

      <div className="card" style={{ marginBottom: 24 }}>
        <h2>{replaceId ? `Upload a new version of "${title}"` : "Add a document"}</h2>
        <p className="muted small">PDF (with selectable text) or TXT, up to 25 MB. It is cut into passages, embedded on this computer and becomes searchable immediately. Uploading a file with the same name as an existing document creates a new version; the old version is archived, not deleted.</p>
        <div className="grid" style={{ gridTemplateColumns: "1.2fr 1.2fr 1fr 1.2fr auto", alignItems: "end" }}>
          <div><label>File</label><input type="file" accept=".pdf,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
          <div><label>Title</label><input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="For example SECP Startup Guide 2026" /></div>
          <div><label>Agent / domain</label>
            <select value={domain} onChange={(e) => setDomain(e.target.value)}>
              {Object.entries(DOMAIN_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          <div><label>Change note</label><input value={note} onChange={(e) => setNote(e.target.value)} placeholder="For example 2026 amendment" /></div>
          <button className="btn" disabled={!file || !title.trim() || uploading} onClick={upload}>
            {uploading ? <Spinner /> : <Icon name="upload" size={15} />} {replaceId ? "Upload version" : "Add"}
          </button>
        </div>
        {replaceId && <button className="btn ghost sm" style={{ marginTop: 8 }} onClick={() => { setReplaceId(""); setTitle(""); }}>Cancel update</button>}
        {msg && <div className={msg.ok ? "warn" : "err"} style={{ marginTop: 12, ...(msg.ok ? { background: "var(--mint)", borderColor: "#bfe5de", color: "#0b5d55" } : {}) }}>{msg.text}</div>}
      </div>

      <div className="card">
        <div className="row" style={{ marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>Documents {filter && <DomainChip domain={filter} />}</h2>
          <span className="spacer" />
          {filter && <button className="btn ghost sm" onClick={() => setFilter("")}>Show all</button>}
        </div>
        <table>
          <thead><tr><th>Title</th><th>Domain</th><th>Version</th><th>Pages</th><th>Passages</th><th>Source</th><th></th></tr></thead>
          <tbody>
            {shown.map((d) => (
              <tr key={d.doc_id}>
                <td><b>{d.title}</b><div className="muted small">{d.doc_id}, added {formatDate(d.added_at)}</div>
                  {d.flags && <div className="bad small">Marked for review: contains instruction-like text</div>}</td>
                <td><DomainChip domain={d.domain} /></td>
                <td><button className="btn ghost sm" onClick={() => showVersions(d)}>v{d.version ?? 1}</button></td>
                <td>{d.pages}</td>
                <td>{d.n_chunks}</td>
                <td className="small">{d.url ? <a href={d.url} target="_blank" rel="noreferrer">{new URL(d.url).hostname.replace("www.", "")}</a> : "uploaded"}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button className="btn ghost sm" onClick={() => startReplace(d)}>Update</button>
                  <button className="btn ghost sm" style={{ color: "var(--red)" }} onClick={() => remove(d)}>Remove</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {versions && (
        <div className="drawer-bg" onClick={() => setVersions(null)}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <h2>Version history</h2>
            <p className="muted small">{versions.doc.title}</p>
            <table>
              <thead><tr><th>Version</th><th>Date</th><th>By</th><th>Passages</th><th>Status</th></tr></thead>
              <tbody>{versions.rows.map((v) => (
                <tr key={v.version}><td>v{v.version}</td><td className="small">{formatDate(v.added_at)}</td><td className="small">{v.added_by}</td><td>{v.n_chunks}</td><td className="small">{v.status}{v.note ? `: ${v.note}` : ""}</td></tr>
              ))}</tbody>
            </table>
            <button className="btn ghost" style={{ marginTop: 14 }} onClick={() => setVersions(null)}>Close</button>
          </div>
        </div>
      )}
    </div>
  );
}
