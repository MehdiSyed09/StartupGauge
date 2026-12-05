import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { renderGoogleButton, type AuthConfig, type User } from "../auth";
import { Icon } from "../components/ui";
import { getLang, t } from "../lib/i18n";
import { emailProblem, passwordProblem, passwordStrength } from "../lib/validate.js";

type Tab = "signin" | "signup" | "demo";

const OCCUPATIONS = ["Founder or co-founder", "Planning to start a business", "Student", "Employee at a startup",
  "Investor or mentor", "Teacher or researcher", "Other"];

type Hint = { tab: "signin" | "signup"; email: string; invite?: string } | null;

export function LoginPage({ config, onLogin, hint, langBtn }: { config: AuthConfig; onLogin: (u: User) => void; hint?: Hint; langBtn?: ReactNode }) {
  const [tab, setTab] = useState<Tab>(hint?.tab ?? (config.email_login ? "signin" : "demo"));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ name: "", email: hint?.email ?? "", password: "", password2: "", occupation: "", organisation: "",
    city: "", reason: "", terms: false });
  // Module 1: "check your inbox" after sign-up, "forgot password", "remember me"
  const [view, setView] = useState<"form" | "inbox" | "forgot">("form");
  const [remember, setRemember] = useState(true);
  const [note, setNote] = useState("");
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState("");
  const gbtn = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!config.google_client_id || !gbtn.current || tab === "demo") return;
    renderGoogleButton(gbtn.current, config.google_client_id, async (credential) => {
      setBusy(true); setErr("");
      try { onLogin(await api.post<User>("/api/auth/google", { credential })); }
      catch (e) { setErr((e as Error).message); }
      finally { setBusy(false); }
    }).catch((e) => setErr((e as Error).message));
  }, [config.google_client_id, onLogin, tab]);

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const blur = (k: string) => () => setTouched({ ...touched, [k]: true });

  const problems: Record<string, string> = {};
  if (tab !== "demo") {
    const ep = emailProblem(f.email); if (ep) problems.email = ep;
    if (!f.password) problems.password = "Enter your password.";
  }
  if (tab === "signup") {
    const pp = passwordProblem(f.password); if (pp) problems.password = pp;
    if (f.password2 !== f.password) problems.password2 = "The two passwords do not match.";
    if (!f.terms) problems.terms = "Please accept the terms to continue.";
  }
  if (tab !== "signin") {
    if (f.name.trim().length < 2) problems.name = "Enter your name.";
    if (!f.occupation) problems.occupation = "Choose what you do.";
  }
  const show = (k: string) => (touched[k] || touched._submit) && problems[k] ? <div className="field-err">{problems[k]}</div> : null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched({ ...touched, _submit: true });
    if (Object.keys(problems).length) return;
    setBusy(true); setErr("");
    try {
      let u: User;
      if (tab === "signin") u = await api.post<User>("/api/auth/signin", { email: f.email, password: f.password, code, remember });
      else if (tab === "signup") {
        u = await api.post<User>("/api/auth/signup", { name: f.name, email: f.email, password: f.password,
          occupation: f.occupation, organisation: f.organisation, accept_terms: f.terms, language: getLang(), invite_token: hint?.invite ?? "" });
        if (u.verify_needed) { setView("inbox"); setNote(""); return; }
        if (hint?.invite) try { sessionStorage.removeItem("sg_invite"); } catch { /* blocked */ }   // joined while signing up
      }
      else u = await api.post<User>("/api/auth/demo", { name: f.name, occupation: f.occupation, organisation: f.organisation,
        city: f.city, reason: f.reason });
      onLogin(u);
    } catch (e2) {
      const m = (e2 as Error).message;
      if (m.includes("6-digit code")) { setNeedCode(true); setErr(needCode ? m : ""); }
      else setErr(m);
    } finally { setBusy(false); }
  };

  const resend = async () => {
    setNote("");
    try { const r = await api.post<{ message: string }>("/api/auth/resend-verification", { email: f.email }); setNote(r.message); }
    catch (e) { setNote((e as Error).message); }
  };
  const forgot = async () => {
    const ep = emailProblem(f.email);
    if (ep) { setErr(ep); return; }
    setBusy(true); setErr(""); setNote("");
    try { const r = await api.post<{ message: string }>("/api/auth/forgot", { email: f.email }); setNote(r.message); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  const unverified = err.includes("confirm your email");

  const strength = passwordStrength(f.password) as number;
  const tabs: { k: Tab; label: string }[] = [
    ...(config.email_login ? [{ k: "signin" as Tab, label: "Sign in" }, { k: "signup" as Tab, label: "Create account" }] : []),
    ...(config.demo_login ? [{ k: "demo" as Tab, label: "Try a demo" }] : []),
  ];

  return (
    <div className="auth">
      <section className="auth-left">
        <div className="brand"><img src="/logo.svg" alt="" /><span>Startup<b>Gauge</b></span></div>
        <h1>Know which laws apply to your startup, <b>with the source for every answer.</b></h1>
        <p>Built for founders in Pakistan. Ask in English or Urdu and get answers taken from the actual laws, regulator guides and standards.</p>
        <div className="points">
          <div className="point"><span className="ico"><Icon name="target" /></span><div><b>A checklist for your startup</b><span>Answer four short steps and see which registrations, taxes and standards apply to you.</span></div></div>
          <div className="point"><span className="ico"><Icon name="search" /></span><div><b>Answers you can check</b><span>Every fact links to the document, section and page it came from.</span></div></div>
          <div className="point"><span className="ico"><Icon name="coin" /></span><div><b>Funding and pitching help</b><span>Where to find investors in Pakistan, what they will ask, and how to build your deck.</span></div></div>
        </div>
        <div style={{ marginTop: "auto", fontSize: 12, color: "#8fa0bd" }}>FYP Group 17, COMSATS University Islamabad</div>
      </section>

      <section className="auth-right">
        {langBtn && <div className="auth-lang">{langBtn}</div>}
        {view === "inbox" && (
          <div className="auth-card">
            <h1 style={{ fontSize: 24 }}>Check your inbox</h1>
            <p>{t("We sent a link to {email}. Open it to confirm your email, then sign in. The link works for 3 days.", { email: f.email })}</p>
            <p className="muted small">No email? Look in spam, or send it again. On a laptop without an email account set up, the email is saved in the StartupGauge folder under data\outbox.</p>
            {note && <div className="okbox" style={{ margin: "10px 0" }}>{note}</div>}
            <button className="btn block" onClick={resend}>Resend email</button>
            <button className="btn ghost block" style={{ marginTop: 8 }} onClick={() => { setView("form"); setTab("signin"); setF({ ...f, password: "" }); }}>Go to sign in</button>
          </div>
        )}
        {view === "forgot" && (
          <div className="auth-card">
            <h1 style={{ fontSize: 24 }}>Forgot password?</h1>
            <p className="muted small">Enter your email. If it has an account, we send a link to choose a new password. The link works for 1 hour.</p>
            <div className="field"><label>Email</label><input type="email" value={f.email} onChange={set("email")} autoComplete="email" placeholder="you@example.com" /></div>
            {err && <div className="err" style={{ margin: "10px 0" }}>{err}</div>}
            {note && <div className="okbox" style={{ margin: "10px 0" }}>{note}</div>}
            <button className="btn block" disabled={busy} onClick={forgot}>{busy ? "Please wait" : "Send reset link"}</button>
            <button className="btn ghost block" style={{ marginTop: 8 }} onClick={() => { setView("form"); setErr(""); setNote(""); }}>Back to sign in</button>
          </div>
        )}
        {view === "form" && <form className="auth-card" onSubmit={submit} noValidate>
          <h1 style={{ fontSize: 24, marginBottom: 4 }}>{tab === "signin" ? "Welcome back" : tab === "signup" ? "Create your account" : "Try StartupGauge"}</h1>
          <p className="muted small" style={{ marginTop: 0 }}>
            {tab === "demo" ? "A demo account lasts until you delete it. Tell us a little about yourself so answers fit you."
              : "Your account keeps your startup profile, checklist and chats."}
          </p>
          {tabs.length > 1 && (
            <div className="seg-tabs" style={{ gridTemplateColumns: `repeat(${tabs.length}, 1fr)` }}>
              {tabs.map((t) => <button type="button" key={t.k} className={tab === t.k ? "on" : ""} onClick={() => { setTab(t.k); setErr(""); setTouched({}); }}>{t.label}</button>)}
            </div>
          )}

          {tab !== "signin" && (
            <>
              <div className="field"><label>Full name</label><input value={f.name} onChange={set("name")} onBlur={blur("name")} autoComplete="name" placeholder="Your name" />{show("name")}</div>
              <div className="field"><label>What do you do?</label>
                <select value={f.occupation} onChange={set("occupation")} onBlur={blur("occupation")}>
                  <option value="">Choose one</option>
                  {OCCUPATIONS.map((o) => <option key={o}>{o}</option>)}
                </select>{show("occupation")}
              </div>
              <div className="field"><label>Startup or organisation <span className="muted">(optional)</span></label><input value={f.organisation} onChange={set("organisation")} placeholder="For example COMSATS, or your startup's name" /></div>
            </>
          )}
          {tab === "demo" && (
            <>
              <div className="field"><label>City <span className="muted">(optional)</span></label><input value={f.city} onChange={set("city")} placeholder="For example Lahore" /></div>
              <div className="field"><label>What would you like to find out? <span className="muted">(optional)</span></label><input value={f.reason} onChange={set("reason")} placeholder="For example how to register my company" /></div>
            </>
          )}
          {tab !== "demo" && (
            <>
              <div className="field"><label>Email</label><input type="email" value={f.email} onChange={set("email")} onBlur={blur("email")} autoComplete="email" placeholder="you@example.com" />{show("email")}</div>
              <div className="field"><label>Password</label><input type="password" value={f.password} onChange={set("password")} onBlur={blur("password")} autoComplete={tab === "signup" ? "new-password" : "current-password"} />
                {tab === "signup" && f.password && <div className="strength">{[0, 1, 2, 3].map((i) => <i key={i} className={i < strength ? "on" : ""} />)}</div>}
                {tab === "signup" && <div className="muted small" style={{ marginTop: 4 }}>At least 10 characters, with a letter and a number. Not like your email or name.</div>}
                {show("password")}
              </div>
            </>
          )}
          {tab === "signin" && needCode && (
            <div className="field"><label>Code from your authenticator app</label>
              <input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" placeholder="6-digit code, or a backup code" autoFocus />
              <div className="muted small" style={{ marginTop: 4 }}>Two-step verification is on for this account.</div>
            </div>
          )}
          {tab === "signup" && (
            <>
              <div className="field"><label>Confirm password</label><input type="password" value={f.password2} onChange={set("password2")} onBlur={blur("password2")} autoComplete="new-password" />{show("password2")}</div>
              <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontWeight: 400, fontSize: 12.5 }}>
                <input type="checkbox" checked={f.terms} onChange={(e) => setF({ ...f, terms: e.target.checked })} style={{ width: "auto", marginTop: 2 }} />
                <span>{t("I agree to the")} <a href="#/terms" target="_blank" rel="noreferrer">{t("terms")}</a> {t("and")} <a href="#/privacy" target="_blank" rel="noreferrer">{t("privacy notice")}</a>.</span>
              </label>{show("terms")}
              <p className="muted small" style={{ margin: "8px 0 0" }}>StartupGauge gives guidance, not legal advice.</p>
            </>
          )}

          {tab === "signin" && (
            <div className="row" style={{ justifyContent: "space-between", marginTop: 4 }}>
              <label style={{ display: "flex", gap: 6, alignItems: "center", fontWeight: 400, fontSize: 12.5, margin: 0 }}>
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} style={{ width: "auto" }} />Remember me</label>
              <button type="button" className="linkish" onClick={() => { setView("forgot"); setErr(""); setNote(""); }}>Forgot password?</button>
            </div>
          )}
          {err && <div className="err" style={{ margin: "12px 0" }}>{err}</div>}
          {unverified && <button type="button" className="btn ghost block" onClick={resend}>Resend email</button>}
          {unverified && note && <div className="okbox" style={{ marginTop: 8 }}>{note}</div>}
          <button className="btn block" disabled={busy} style={{ marginTop: 14 }}>
            {busy ? "Please wait" : tab === "signin" ? "Sign in" : tab === "signup" ? "Create account" : "Start the demo"}
          </button>

          {tab !== "demo" && (
            <>
              <div className="or">or</div>
              {config.google_client_id
                ? <div ref={gbtn} style={{ display: "flex", justifyContent: "center", minHeight: 44 }} />
                : <p className="muted small" style={{ textAlign: "center" }}>Google sign-in appears here once the admin adds a Google Client ID (see docs/GOOGLE_SIGN_IN.md).</p>}
            </>
          )}
          <p className="muted small" style={{ marginTop: 22, textAlign: "center" }}>We store your name, email, startup profile and chats. You can download or delete them from your account page.</p>
        </form>}
      </section>
    </div>
  );
}
