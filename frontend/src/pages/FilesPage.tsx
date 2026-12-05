// The organization's own documents (PDF, DOCX, TXT): private to this workspace, searched for every member's questions.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";
import { formatDate } from "../lib/format.js";

interface FileRow { id: string; name: string; type: string; size_bytes: number; uploaded_by: string; created_at: string; status: string; can_delete: boolean;
  passages: number | null; error: string | null; warning: string | null }
interface FilesResp { files: FileRow[]; limit: { allowed: boolean; used: number; limit: number; message: string }; max_mb: number;
  can_upload: boolean; members_can_upload: boolean; searchable: boolean }

const size = (b: number) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
const STATUS: Record<string, string> = { stored: "Waiting", processing: "Reading", ready: "Searchable", failed: "Failed" };

export function FilesPage({ canUpload }: { canUpload: boolean }) {
  const [data, setData] = useState<FilesResp | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const load = useCallback(() => api.get<FilesResp>("/api/workspace/files").then(setData).catch((e) => setMsg({ ok: false, text: (e as Error).message })), []);
  useEffect(() => { load(); }, [load]);
  const working = !!data?.files.some((f) => f.status === "stored" || f.status === "processing");
  useEffect(() => {                                // follow the indexing until every file is searchable or failed
    if (!working) return;
    const tm = setTimeout(load, 2000);
    return () => clearTimeout(tm);
  }, [working, data, load]);

  const send = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true); setMsg(null);
    for (const f of Array.from(files)) {
      const fd = new FormData();
      fd.append("file", f);
      try { await api.post("/api/workspace/files", fd); setMsg({ ok: true, text: t("{name} uploaded.", { name: f.name }) }); }
      catch (e) { setMsg({ ok: false, text: `${f.name}: ${(e as Error).message}` }); break; }
    }
    setBusy(false); load();
    if (input.current) input.current.value = "";
  };
  const remove = async (id: string) => {
    setMsg(null);
    try { await api.del(`/api/workspace/files/${id}`); load(); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };

  return (
    <div className="page">
      <div className="page-head"><div><h1>Files</h1>
        <p>{t("Your organization's own documents. Everyone in this workspace gets answers from them, with the file shown as the source. Other organizations can never see or search them.")}</p></div>
        {data && <span className="chip">{t("{a} of {b} files", { a: data.limit.used, b: data.limit.limit })}</span>}</div>
      {data && canUpload && !data.can_upload && (
        <div className="banner" style={{ marginBottom: 12 }}>{t("In this workspace only admins add documents, because every file changes the answers the whole team gets.")}</div>
      )}
      {canUpload && data?.can_upload !== false && (
        <div className={`dropzone ${drag ? "on" : ""}`} onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}>
          <Icon name="upload" size={26} />
          <b>{busy ? t("Uploading") : t("Drag files here, or click to choose")}</b>
          <span className="muted small">{t("PDF, Word (.docx) or text (.txt), up to {n} MB each", { n: data?.max_mb ?? 5 })}</span>
          <input ref={input} type="file" accept=".pdf,.docx,.txt" multiple hidden onChange={(e) => send(e.target.files)} />
        </div>
      )}
      {msg && <div className={msg.ok ? "okbox" : "err"} style={{ marginTop: 12 }}>{msg.text}</div>}
      <div className="card" style={{ marginTop: 16 }}>
        {!data ? <Spinner /> : !data.files.length ? <p className="muted">No files yet.</p> : (
          <table>
            <thead><tr><th>Name</th><th>Type</th><th>Size</th><th>Uploaded by</th><th>Date</th><th>Status</th><th /></tr></thead>
            <tbody>{data.files.map((f) => (
              <tr key={f.id}>
                <td>
                  <a data-no-translate href={`/api/workspace/files/${f.id}/download`}>{f.name}</a>
                  {f.status === "failed" && f.error && <div className="bad small">{t(f.error)}</div>}
                  {f.warning && <div className="muted small">{t("Contains text that looks like instructions. It is only ever used as quoted text.")}</div>}
                </td>
                <td>{f.type.toUpperCase()}</td><td>{size(f.size_bytes)}</td><td data-no-translate>{f.uploaded_by}</td>
                <td>{formatDate(f.created_at)}</td>
                <td><span className={`chip ${f.status === "ready" ? "ok" : f.status === "failed" ? "bad" : ""}`}>{t(STATUS[f.status] ?? f.status)}</span>
                  {f.status === "ready" && f.passages ? <div className="muted small">{t(f.passages === 1 ? "1 passage" : "{n} passages", { n: f.passages })}</div> : null}</td>
                <td style={{ textAlign: "end" }}>{f.can_delete && <button className="btn ghost sm" onClick={() => remove(f.id)}><Icon name="trash" size={14} /> Delete</button>}</td>
              </tr>))}</tbody>
          </table>)}
      </div>
    </div>
  );
}
