import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDate } from "../lib/format.js";

interface Row { id: string; name: string; email: string; provider: string; role: "admin" | "founder"; occupation: string | null;
  created_at: string; last_login: string | null; onboarded: boolean }

export function UsersPage({ me }: { me: string }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = () => api.get<Row[]>("/api/admin/users").then(setRows).catch((e) => setMsg({ ok: false, text: e.message }));
  useEffect(() => { load(); }, []);
  const setRole = async (r: Row, role: Row["role"]) => {
    setMsg(null);
    try { await api.put(`/api/admin/users/${r.id}/role`, { role }); setMsg({ ok: true, text: `${r.name} is now ${role === "admin" ? "an admin" : "a founder"}.` }); load(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const how = (p: string) => (p === "google" ? "Google" : p === "demo" ? "Demo" : "Email");
  return (
    <div className="page">
      <div className="page-head"><div><h1>Users and roles</h1>
        <p>Founders can ask questions and manage their own account. Admins can also manage documents, keys, evaluations and users.
          The first real account is the admin; demo accounts are always founders.</p></div></div>
      {msg && <div className={msg.ok ? "okbox" : "err"} style={{ marginBottom: 12 }}>{msg.text}</div>}
      <div className="card">
        <table>
          <thead><tr><th>Name</th><th>Sign-in</th><th>Occupation</th><th>Profile</th><th>Joined</th><th>Last sign-in</th><th>Role</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}>
              <td><b>{r.name}</b><div className="muted small">{r.email || "demo account"}</div></td>
              <td className="small">{how(r.provider)}</td>
              <td className="small">{r.occupation || ""}</td>
              <td className="small">{r.onboarded ? "complete" : "not yet"}</td>
              <td className="small">{formatDate(r.created_at)}</td>
              <td className="small">{r.last_login ? formatDate(r.last_login) : ""}</td>
              <td>
                <select value={r.role} disabled={r.provider === "demo" || r.id === me} onChange={(e) => setRole(r, e.target.value as Row["role"])} style={{ width: "auto" }}>
                  <option value="founder">Founder</option><option value="admin">Admin</option>
                </select>
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
