// Module 1: pages opened from email links (confirm email, reset password, invite) and the terms and privacy pages.
import { useEffect, useState } from "react";
import { api } from "../api";
import type { User } from "../auth";
import { Icon, Spinner } from "../components/ui";
import { t } from "../lib/i18n";
import { passwordProblem } from "../lib/validate.js";

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="wizard-wrap">
      <div className="wizard" style={{ maxWidth: 520 }}>
        <div className="brand" style={{ justifyContent: "center", marginBottom: 18 }}><img src="/logo.svg" alt="" style={{ height: 34 }} /><span className="brand-name">Startup<b>Gauge</b></span></div>
        <div className="card" style={{ padding: 26 }}>
          <h1 style={{ fontSize: 22 }}>{title}</h1>
          {children}
        </div>
      </div>
    </div>
  );
}

export function VerifyPage({ token, goSignIn }: { token: string; goSignIn: () => void }) {
  const [state, setState] = useState<"busy" | "ok" | "err">("busy");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api.post<{ verified: boolean; already: boolean }>("/api/auth/verify", { token })
      .then((r) => { setState("ok"); setMsg(r.already ? "Your email was already confirmed." : "Your email is confirmed."); })
      .catch((e) => { setState("err"); setMsg((e as Error).message); });
  }, [token]);
  return (
    <Shell title="Confirm your email">
      {state === "busy" && <p><Spinner /> Checking the link</p>}
      {state !== "busy" && <div className={state === "ok" ? "okbox" : "err"} style={{ margin: "12px 0" }}>{msg}</div>}
      {state === "ok" && <p className="muted">You can now sign in with your email and password.</p>}
      <button className="btn block" onClick={goSignIn}>Go to sign in</button>
    </Shell>
  );
}

export function ResetPage({ token, goSignIn }: { token: string; goSignIn: () => void }) {
  const [pw, setPw] = useState({ a: "", b: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const problem = passwordProblem(pw.a) || (pw.a !== pw.b ? "The two passwords do not match." : "");
  const save = async () => {
    if (problem) { setMsg({ ok: false, text: problem }); return; }
    setBusy(true);
    try { await api.post("/api/auth/reset", { token, password: pw.a }); setMsg({ ok: true, text: "Your password is changed. Every device was signed out; sign in again with the new password." }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
    finally { setBusy(false); }
  };
  return (
    <Shell title="Choose a new password">
      {!msg?.ok && (
        <>
          <p className="muted small">At least 10 characters, with a letter and a number. Not like your email or name.</p>
          <div className="field"><label>New password</label><input type="password" autoComplete="new-password" value={pw.a} onChange={(e) => setPw({ ...pw, a: e.target.value })} /></div>
          <div className="field"><label>New password again</label><input type="password" autoComplete="new-password" value={pw.b} onChange={(e) => setPw({ ...pw, b: e.target.value })} /></div>
        </>
      )}
      {msg && <div className={msg.ok ? "okbox" : "err"} style={{ margin: "12px 0" }}>{msg.text}</div>}
      {msg?.ok ? <button className="btn block" onClick={goSignIn}>Go to sign in</button>
        : <button className="btn block" disabled={busy} onClick={save}>{busy ? "Please wait" : "Save new password"}</button>}
    </Shell>
  );
}

interface InviteInfo { status: string; workspace?: string; role?: string; email?: string; message?: string; signed_in_as?: string }

export function InvitePage({ token, user, onJoined, goSignUp, goSignIn }: { token: string; user: User | null;
  onJoined: () => void; goSignUp: (email: string) => void; goSignIn: (email: string) => void }) {
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get<InviteInfo>(`/api/invites/${token}`).then(setInfo).catch((e) => setErr((e as Error).message)); }, [token, user]);
  const accept = async () => {
    setBusy(true); setErr("");
    try { await api.post(`/api/invites/${token}/accept`); sessionStorageDel("sg_invite"); onJoined(); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  if (!info) return <Shell title="Invitation">{err ? <div className="err">{err}</div> : <Spinner />}</Shell>;
  const role = t(info.role === "admin" ? "Admin" : "Member");
  return (
    <Shell title={info.workspace ? t("Join {ws}", { ws: info.workspace }) : "Invitation"}>
      {info.status === "open" && !user && (
        <>
          <p>{t("Sign up or log in to join {ws} as {role}.", { ws: info.workspace ?? "", role })}</p>
          <p className="muted small">{t("The invite was sent to {email}. Use that email.", { email: info.email ?? "" })}</p>
          <div className="row" style={{ marginTop: 14 }}>
            <button className="btn" onClick={() => goSignUp(info.email || "")}>Create an account</button>
            <button className="btn ghost" onClick={() => goSignIn(info.email || "")}>I already have an account</button>
          </div>
        </>
      )}
      {info.status === "open" && user && (
        <>
          <p>{t("You are invited to {ws} as {role}.", { ws: info.workspace ?? "", role })}</p>
          <button className="btn block" disabled={busy} onClick={accept}>{busy ? "Please wait" : "Accept and join"}</button>
        </>
      )}
      {info.status !== "open" && <div className="err" style={{ margin: "12px 0" }}>{info.message}</div>}
      {err && <div className="err" style={{ marginTop: 12 }}>{err}</div>}
    </Shell>
  );
}

function sessionStorageDel(k: string) { try { sessionStorage.removeItem(k); } catch { /* blocked */ } }

export function TermsPage({ back }: { back: () => void }) {
  return (
    <div className="page" style={{ maxWidth: 820 }}>
      <button className="btn ghost sm" onClick={back}><Icon name="chevron" size={14} /> Back</button>
      <h1 style={{ marginTop: 14 }}>Terms of use</h1>
      <p className="muted small">StartupGauge, FYP Group 17, COMSATS University Islamabad. Last updated November 2026.</p>
      <div className="card" style={{ marginTop: 14, lineHeight: 1.7 }}>
        <h3>1. What StartupGauge is</h3>
        <p>StartupGauge explains what Pakistani laws, regulator guides and standards say, with the source for every answer. StartupGauge gives guidance, not legal advice. For decisions with legal or financial risk, speak to a qualified lawyer or tax adviser.</p>
        <h3>2. Your account</h3>
        <p>Keep your password private. One account is for one person. You are responsible for what is done with your account. We may deactivate accounts that misuse the service.</p>
        <h3>3. Workspaces and plans</h3>
        <p>A workspace belongs to one startup. Its admins decide who joins. Plans are shown in demo mode: no payment is taken, and limits may change while the project is being tested.</p>
        <h3>4. Fair use</h3>
        <p>Do not upload files you have no right to share, and do not use abusive words. A content filter refuses messages with words that are not allowed.</p>
        <h3>5. No guarantee</h3>
        <p>Laws change. We try to keep the documents current, but an answer can be out of date or incomplete. Always check the linked source.</p>
      </div>
    </div>
  );
}

export function PrivacyPage({ back }: { back: () => void }) {
  return (
    <div className="page" style={{ maxWidth: 820 }}>
      <button className="btn ghost sm" onClick={back}><Icon name="chevron" size={14} /> Back</button>
      <h1 style={{ marginTop: 14 }}>Privacy notice</h1>
      <p className="muted small">What we keep, why, and how you can remove it.</p>
      <div className="card" style={{ marginTop: 14, lineHeight: 1.7 }}>
        <h3>What we keep</h3>
        <p>Your name, email, occupation and password (stored only as a scrambled hash), your startup profile, your workspace, files you upload, your chats and the questions you ask.</p>
        <h3>Why</h3>
        <p>To sign you in, to tailor answers to your startup, and to keep the service safe. Usage counts (for plan limits and analytics) store no names, emails or text.</p>
        <h3>Who sees it</h3>
        <p>Members of your workspace see its profile and files. The StartupGauge team can see accounts to run the service. Nothing is sold. Questions are sent to the AI provider only to write the answer.</p>
        <h3>Your choices</h3>
        <p>On the Account page you can download all your data, clear your chat history, or delete your account. Uploaded files are stored privately and can be deleted at any time.</p>
      </div>
    </div>
  );
}
