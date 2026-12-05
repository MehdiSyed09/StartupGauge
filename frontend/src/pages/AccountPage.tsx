import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { User } from "../auth";
import { formatDate, timeAgo } from "../lib/format.js";
import { passwordProblem } from "../lib/validate.js";
import { getLang, setLang, t } from "../lib/i18n";
import type { UserSettings } from "../types";

type Tab = "details" | "security" | "prefs" | "data" | "delete";
const TABS: { k: Tab; label: string }[] = [
  { k: "details", label: "Your details" }, { k: "security", label: "Sign-in and security" },
  { k: "prefs", label: "Answer preferences" }, { k: "data", label: "Your data" }, { k: "delete", label: "Delete account" },
];

function Note({ msg }: { msg: { ok: boolean; text: string } | null }) {
  if (!msg) return null;
  return <div className={msg.ok ? "okbox" : "err"} style={{ marginTop: 12 }}>{msg.text}</div>;
}

export function AccountPage({ user, onChanged, onDeleted }: { user: User; onChanged: (u: User) => void; onDeleted: () => void }) {
  const [tab, setTab] = useState<Tab>("details");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [d, setD] = useState({ name: user.name, occupation: user.occupation ?? "", organisation: user.organisation ?? "", city: user.city ?? "" });
  const [pw, setPw] = useState({ current: "", next: "", again: "" });
  const [st, setSt] = useState<UserSettings>(user.settings ?? { language: "auto", answer_length: "normal", email_updates: false });
  const [del, setDel] = useState({ confirm: "", password: "" });

  const run = async (fn: () => Promise<string>) => {
    setMsg(null);
    try { setMsg({ ok: true, text: await fn() }); } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const switchTab = (k: Tab) => { setTab(k); setMsg(null); };
  const how = user.provider === "google" ? "Google" : user.provider === "demo" ? "a demo account" : "email and password";

  const exportData = () => run(async () => {
    const data = await api.get<unknown>("/api/account/export");
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url; a.download = "startupgauge-my-data.json"; a.click();
    URL.revokeObjectURL(url);
    return "Your data was downloaded as a JSON file.";
  });

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Account and privacy</h1><p>{t("Signed in with {how}. Member since {date}. Role: {role}.", { how: t(how), date: formatDate(user.created_at), role: t(user.role === "admin" ? "Admin" : "Founder") })}</p></div>
      </div>
      <div className="settings-grid">
        <div className="side-tabs">
          {TABS.map((t) => <button key={t.k} className={tab === t.k ? "on" : ""} onClick={() => switchTab(t.k)}>{t.label}</button>)}
        </div>
        <div>
          {tab === "details" && (
            <div className="card">
              <h2>Your details</h2>
              <p className="muted small">Used to address you and to tailor answers. Your startup's details are in the startup profile.</p>
              <div className="grid g2">
                <div><label>Full name</label><input value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} /></div>
                <div><label>Email</label><input value={user.email.endsWith(".local") ? "Demo account, no email" : user.email} disabled /></div>
                <div><label>Occupation</label><input value={d.occupation} onChange={(e) => setD({ ...d, occupation: e.target.value })} /></div>
                <div><label>Startup or organisation</label><input value={d.organisation} onChange={(e) => setD({ ...d, organisation: e.target.value })} /></div>
                <div><label>City</label><input value={d.city} onChange={(e) => setD({ ...d, city: e.target.value })} /></div>
              </div>
              <button className="btn" style={{ marginTop: 14 }} onClick={() => run(async () => { onChanged({ ...user, ...(await api.put<User>("/api/account/details", d)) }); return "Saved."; })}>Save details</button>
              <h3 style={{ marginTop: 22 }}>Page language</h3>
              <p className="muted small">The language of every page and of the emails we send you. Urdu pages read right to left.</p>
              <select value={getLang()} style={{ maxWidth: 240 }} onChange={(e) => {
                const l = e.target.value as "en" | "ur";
                run(async () => { await api.put("/api/account/language", { language: l }); setLang(l); onChanged({ ...user, language: l }); return l === "ur" ? "زبان محفوظ ہو گئی۔" : "Language saved."; });
              }}><option value="en">English</option><option value="ur">اردو (Urdu)</option></select>
              <Note msg={msg} />
            </div>
          )}

          {tab === "security" && (
            <div className="card">
              <h2>{user.provider === "email" ? "Change password" : "Sign-in"}</h2>
              {user.provider === "email" ? (
                <>
                  <div className="grid" style={{ maxWidth: 380 }}>
                    <div><label>Current password</label><input type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" /></div>
                    <div><label>New password</label><input type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} autoComplete="new-password" /></div>
                    <div><label>New password again</label><input type="password" value={pw.again} onChange={(e) => setPw({ ...pw, again: e.target.value })} autoComplete="new-password" /></div>
                  </div>
                  <button className="btn" style={{ marginTop: 14 }} onClick={() => run(async () => {
                    const p = passwordProblem(pw.next);
                    if (p) throw new Error(p);
                    if (pw.next !== pw.again) throw new Error("The two new passwords do not match.");
                    await api.put("/api/account/password", { current_password: pw.current, new_password: pw.next });
                    setPw({ current: "", next: "", again: "" });
                    return "Password changed. Other devices were signed out.";
                  })}>Change password</button>
                </>
              ) : <p className="small">You sign in with {how}, so there is no password to manage here.</p>}
              {user.provider === "email" && <TwoStep user={user} onChanged={onChanged} />}
              <Devices />
              <h3 style={{ marginTop: 22 }}>Sign out everywhere</h3>
              <p className="muted small">Ends every session on every device, including this one. Use it if you signed in on a shared computer.</p>
              <button className="btn ghost" onClick={() => run(async () => {
                await api.post("/api/account/signout-everywhere"); window.location.reload(); return "Signed out.";
              })}>Sign out of all devices</button>
              <Note msg={msg} />
            </div>
          )}

          {tab === "prefs" && (
            <div className="card">
              <h2>Answer preferences</h2>
              <div className="grid g2">
                <div><label>Answer language</label>
                  <select value={st.language} onChange={(e) => setSt({ ...st, language: e.target.value as UserSettings["language"] })}>
                    <option value="auto">Same as my question</option><option value="en">Always English</option><option value="ur">Always Urdu</option>
                  </select></div>
                <div><label>Answer length</label>
                  <select value={st.answer_length} onChange={(e) => setSt({ ...st, answer_length: e.target.value as UserSettings["answer_length"] })}>
                    <option value="short">Short</option><option value="normal">Normal</option><option value="detailed">Detailed</option>
                  </select></div>
              </div>
              <label style={{ display: "flex", gap: 8, alignItems: "center", fontWeight: 400, marginTop: 12 }}>
                <input type="checkbox" checked={st.email_updates} onChange={(e) => setSt({ ...st, email_updates: e.target.checked })} style={{ width: "auto" }} />
                Tell me when laws in my checklist are updated in the knowledge base
              </label>
              <button className="btn" style={{ marginTop: 14 }} onClick={() => run(async () => {
                const u = await api.put<User>("/api/account/settings", st); onChanged({ ...user, ...u }); return "Preferences saved.";
              })}>Save preferences</button>
              <Note msg={msg} />
            </div>
          )}

          {tab === "data" && (
            <div className="card">
              <h2>Your data</h2>
              <p className="small">We keep your account details, startup profile, checklist, chats and the questions you asked. Nothing is sold or shared. Questions are sent to the AI provider only to write the answer.</p>
              <div className="row" style={{ gap: 10, marginTop: 8 }}>
                <button className="btn ghost" onClick={exportData}>Download my data</button>
                <button className="btn ghost" onClick={() => run(async () => {
                  const r = await api.del<{ questions_removed: number; conversations_removed: number }>("/api/account/history");
                  return `Removed ${r.conversations_removed} chats and ${r.questions_removed} questions.`;
                })}>Clear my chat history</button>
              </div>
              <Note msg={msg} />
              <Activity />
            </div>
          )}

          {tab === "delete" && (
            <div className="card danger">
              <h2 style={{ color: "var(--red)" }}>Delete account</h2>
              <p className="small">This permanently deletes your account, startup profile, checklist, chats and every question you asked. It cannot be undone.</p>
              <p className="small muted">You also leave every workspace. A workspace where you are the only member is deleted with its files. If you are the only admin of a workspace that has other members, make one of them admin first (Team page).</p>
              <div className="grid" style={{ maxWidth: 380 }}>
                {user.provider === "email" && <div><label>Your password</label><input type="password" value={del.password} onChange={(e) => setDel({ ...del, password: e.target.value })} /></div>}
                <div><label>Type DELETE to confirm</label><input value={del.confirm} onChange={(e) => setDel({ ...del, confirm: e.target.value })} /></div>
              </div>
              <button className="btn red" style={{ marginTop: 14 }} disabled={del.confirm.trim().toUpperCase() !== "DELETE"}
                onClick={() => run(async () => { await api.del("/api/auth/account", del); onDeleted(); return "Deleted."; })}>Delete my account</button>
              <Note msg={msg} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

interface Device { id: string; device: string; signed_in: string; last_active: string; current: boolean }

function Devices() {
  const [list, setList] = useState<Device[]>([]);
  const [err, setErr] = useState("");
  const load = () => api.get<Device[]>("/api/account/sessions").then(setList).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  const end = async (id: string) => {
    try { await api.del(`/api/account/sessions/${id}`); load(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <>
      <h3 style={{ marginTop: 22 }}>Devices signed in</h3>
      <p className="muted small">If you do not recognise a device, sign it out and change your password.</p>
      <table><tbody>
        {list.map((d) => (
          <tr key={d.id}>
            <td><b>{d.device}</b>{d.current && <span className="chip" style={{ marginLeft: 8 }}>this device</span>}
              <div className="muted small">Signed in {formatDate(d.signed_in)}, last active {timeAgo(d.last_active)}</div></td>
            <td style={{ textAlign: "right" }}>{!d.current && <button className="btn ghost sm" onClick={() => end(d.id)}>Sign out</button>}</td>
          </tr>
        ))}
      </tbody></table>
      {err && <div className="err" style={{ marginTop: 8 }}>{err}</div>}
    </>
  );
}

function TwoStep({ user, onChanged }: { user: User; onChanged: (u: User) => void }) {
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [backup, setBackup] = useState<string[] | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const on = !!user.two_step;

  const start = async () => {
    setMsg(null);
    try {
      const r = await api.post<{ secret: string; otpauth_url: string }>("/api/account/2fa/setup");
      setSetup({ secret: r.secret, qr: await QRCode.toDataURL(r.otpauth_url, { margin: 1, width: 180 }) });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const enable = async () => {
    try {
      const r = await api.post<{ backup_codes: string[] }>("/api/account/2fa/enable", { code });
      setBackup(r.backup_codes); setSetup(null); setCode("");
      onChanged({ ...user, two_step: true });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  const disable = async () => {
    try {
      await api.post("/api/account/2fa/disable", { password: pw, code });
      setPw(""); setCode(""); setMsg({ ok: true, text: "Two-step verification is off." });
      onChanged({ ...user, two_step: false });
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };

  return (
    <>
      <h3 style={{ marginTop: 22 }}>Two-step verification {on && <span className="chip" style={{ marginLeft: 6 }}>on</span>}</h3>
      <p className="muted small">After your password, StartupGauge also asks for a 6-digit code from an authenticator app on your phone
        (Google Authenticator or Microsoft Authenticator), so a stolen password alone is not enough.</p>
      {backup && (
        <div className="okbox" style={{ marginBottom: 10 }}>
          <b>Save these backup codes now.</b> Each one works once if you lose your phone. They will not be shown again.
          <div style={{ fontFamily: "monospace", marginTop: 6, display: "grid", gridTemplateColumns: "repeat(4, auto)", gap: 6 }}>
            {backup.map((c) => <span key={c}>{c}</span>)}
          </div>
        </div>
      )}
      {!on && !setup && <button className="btn ghost" onClick={start}>Turn on two-step verification</button>}
      {!on && setup && (
        <div className="row" style={{ alignItems: "flex-start", gap: 18 }}>
          <img src={setup.qr} alt="QR code for the authenticator app" style={{ width: 180, height: 180, borderRadius: 10, border: "1px solid var(--line)" }} />
          <div style={{ flex: 1, minWidth: 220 }}>
            <ol className="small" style={{ paddingLeft: 18, marginTop: 0 }}>
              <li>Open your authenticator app and scan this code.</li>
              <li>Or type this key by hand: <code>{setup.secret}</code></li>
              <li>Type the 6-digit code the app shows.</li>
            </ol>
            <div className="row"><input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" placeholder="6-digit code" style={{ maxWidth: 160 }} />
              <button className="btn" onClick={enable}>Confirm</button></div>
          </div>
        </div>
      )}
      {on && (
        <div className="grid" style={{ maxWidth: 380 }}>
          <div><label>Your password</label><input type="password" value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          <div><label>Current code or a backup code</label><input value={code} onChange={(e) => setCode(e.target.value)} /></div>
          <button className="btn ghost" onClick={disable}>Turn off two-step verification</button>
        </div>
      )}
      <Note msg={msg} />
    </>
  );
}

function Activity() {
  const [rows, setRows] = useState<{ at: string; event: string; detail: string }[]>([]);
  useEffect(() => { api.get<typeof rows>("/api/account/activity").then(setRows).catch(() => {}); }, []);
  return (
    <>
      <h3 style={{ marginTop: 22 }}>Account activity</h3>
      <p className="muted small">The last 30 security events on your account. Your questions are not listed here.</p>
      <table><tbody>
        {rows.map((r, i) => <tr key={i}><td className="small muted" style={{ whiteSpace: "nowrap" }}>{formatDate(r.at)}</td><td>{r.event}</td><td className="small muted">{r.detail}</td></tr>)}
      </tbody></table>
    </>
  );
}
