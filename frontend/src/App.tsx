import { useCallback, useEffect, useRef, useState } from "react";
import { applyTheme, getTheme, type Theme } from "./lib/theme";
import { api } from "./api";
import { fetchMe, googleForget, googleSignOut, type AuthConfig, type User } from "./auth";
import { Icon } from "./components/ui";
import { initials } from "./lib/format.js";
import { applyLang, setLang, t, useLang } from "./lib/i18n";
import { AccountPage } from "./pages/AccountPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { AskPage } from "./pages/AskPage";
import { InvitePage, PrivacyPage, ResetPage, TermsPage, VerifyPage } from "./pages/AuthPages";
import { ConsolePage } from "./pages/ConsolePage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { FilesPage } from "./pages/FilesPage";
import { GuidesPage } from "./pages/GuidesPage";
import { HealthPage } from "./pages/HealthPage";
import { LabPage } from "./pages/LabPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { LoginPage } from "./pages/LoginPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { StartupPage } from "./pages/StartupPage";
import { SystemPage } from "./pages/SystemPage";
import { UsersPage } from "./pages/UsersPage";
import { QualityPage } from "./pages/QualityPage";
import { CreateWorkspacePage, PlansPage, TeamPage, WorkspaceSettingsPage } from "./pages/WorkspacePages";
import type { Health } from "./types";

export type Page = "ask" | "startup" | "guides" | "account" | "profile" | "docs" | "eval" | "experiments" | "system" | "users"
  | "lab" | "health" | "files" | "team" | "plans" | "wsettings" | "analytics" | "console" | "newws" | "quality";
const MAIN: { key: Page; label: string; icon: string }[] = [
  { key: "ask", label: "Ask", icon: "chat" },
  { key: "startup", label: "My startup", icon: "target" },
  { key: "files", label: "Files", icon: "docs" },
  { key: "guides", label: "Guides", icon: "book" },
];
// Super admin (the StartupGauge team): technical and platform pages. Members and organization admins never see them.
const ADMIN: { key: Page; label: string; icon: string }[] = [
  { key: "console", label: "Console", icon: "shield" },
  { key: "quality", label: "Question quality", icon: "check" },
  { key: "health", label: "Model health", icon: "pulse" },
  { key: "lab", label: "RAG lab", icon: "layers" },
  { key: "docs", label: "Knowledge base", icon: "docs" },
  { key: "eval", label: "Evaluation", icon: "eval" },
  { key: "experiments", label: "Experiments", icon: "flask" },
  { key: "system", label: "System and keys", icon: "system" },
  { key: "users", label: "Users and roles", icon: "user" },
];
// Organization admin: their team, their documents, their question quality, usage and settings.
const ORG: { key: Page; label: string; icon: string }[] = [
  { key: "team", label: "Team and invites", icon: "user" },
  { key: "files", label: "Organization documents", icon: "docs" },
  { key: "quality", label: "Question quality", icon: "check" },
  { key: "analytics", label: "Analytics", icon: "eval" },
  { key: "plans", label: "Plans and usage", icon: "coin" },
  { key: "wsettings", label: "Workspace settings", icon: "system" },
];
const ORG_ONLY = new Set<Page>(["analytics", "wsettings", "plans"]);
const ALL = new Set<string>(["ask", "startup", "guides", "account", "profile", "docs", "eval", "experiments", "system", "users",
  "files", "team", "plans", "wsettings", "analytics", "console", "newws", "quality", "lab", "health"]);
// pages opened from email links, and the terms and privacy pages: they work before signing in
type Public = { kind: "verify" | "reset" | "invite"; token: string } | { kind: "terms" | "privacy" } | null;

function fromHash(): Page {
  const h = window.location.hash.replace("#/", "").split("/")[0];
  return (ALL.has(h) ? h : "ask") as Page;
}
function publicRoute(): Public {
  const [kind, token] = window.location.hash.replace("#/", "").split("/");
  if ((kind === "verify" || kind === "reset" || kind === "invite") && token) return { kind, token };
  if (kind === "terms" || kind === "privacy") return { kind };
  return null;
}

export default function App() {
  const lang = useLang();
  const [page, setPage] = useState<Page>(fromHash);
  const [pub, setPub] = useState<Public>(publicRoute);
  const [health, setHealth] = useState<Health | null>(null);
  const [cfg, setCfg] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [menu, setMenu] = useState<"" | "admin" | "org" | "user" | "ws">("");
  const [pending, setPending] = useState<string | null>(null);
  const [loginHint, setLoginHint] = useState<{ tab: "signin" | "signup"; email: string; invite?: string } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    applyLang();
    // the server may still be starting: keep asking (every 2 s) instead of showing a page without Google sign-in
    let tries = 0;
    const loadCfg = () => api.get<AuthConfig>("/api/auth/config").then(setCfg).catch(() => {
      if (++tries < 60) setTimeout(loadCfg, 2000);
      else setCfg({ google_client_id: null, require_login: true, demo_login: true, email_login: true });
    });
    loadCfg();
    fetchMe().then((u) => { setUser(u); if (u?.language && u.language !== lang) setLang(u.language); });
    const onHash = () => { setPage(fromHash()); setPub(publicRoute()); };
    window.addEventListener("hashchange", onHash);
    const poll = () => api.get<Health>("/api/health").then(setHealth).catch(() => setHealth(null));
    poll();
    const tm = setInterval(poll, 20000);
    const close = (e: MouseEvent) => { if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenu(""); };
    document.addEventListener("mousedown", close);
    return () => { window.removeEventListener("hashchange", onHash); clearInterval(tm); document.removeEventListener("mousedown", close); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const go = useCallback((p: Page) => { window.location.hash = `/${p}`; setPage(p); setPub(null); setMenu(""); window.scrollTo(0, 0); }, []);
  const askAbout = useCallback((q: string) => { setPending(q); go("ask"); }, [go]);
  const onLogin = useCallback(async (u: User) => {
    const me = (await fetchMe()) ?? u;                 // /me also says whether onboarding is done
    setUser(me);
    if (me.language && me.language !== "en") setLang(me.language);
    const invite = sessionStorageGet("sg_invite");
    if (invite) { window.location.hash = `/invite/${invite}`; setPub({ kind: "invite", token: invite }); return; }
    // first login: create the workspace, then the profile; later logins: the dashboard
    go(!me.workspace ? "newws" : me.onboarded ? "startup" : "profile");
  }, [go]);
  const refreshUser = useCallback(() => fetchMe().then((u) => { setUser(u); return u; }), []);
  const logout = async () => {
    await api.post("/api/auth/logout").catch(() => null);
    googleSignOut();
    setUser(null); go("ask");
  };
  const [theme, setTheme] = useState<Theme>(getTheme());
  const switchLang = async () => {
    const next = lang === "ur" ? "en" : "ur";
    setLang(next);
    if (user) api.put("/api/account/language", { language: next }).catch(() => null);
  };
  const switchWs = async (id: string) => {
    setMenu("");
    await api.post(`/api/workspaces/${id}/switch`).catch(() => null);
    const u = await refreshUser();
    go(u && !u.onboarded ? "profile" : "startup");
  };

  if (cfg === null || user === undefined) return null;
  const themeBtn = (
    <button className="lang-btn theme-btn" onClick={() => { const n = theme === "dark" ? "light" : "dark"; applyTheme(n); setTheme(n); }}
      title={theme === "dark" ? "Light mode" : "Dark mode"} aria-label={theme === "dark" ? "Light mode" : "Dark mode"}>
      <Icon name={theme === "dark" ? "sun" : "moon"} size={16} />
      <span className="theme-label">{t(theme === "dark" ? "Light mode" : "Dark mode")}</span>
    </button>
  );
  const langBtn = <>{themeBtn}<button className="lang-btn" onClick={switchLang} title="Language">{lang === "ur" ? "English" : "اردو"}</button></>;

  if (pub && pub.kind !== "invite") {
    const toSignIn = () => { window.location.hash = "/ask"; setPub(null); setLoginHint(null); };
    return (
      <div className="shell public">
        <div className="public-lang">{langBtn}</div>
        {pub.kind === "verify" && <VerifyPage token={pub.token} goSignIn={toSignIn} />}
        {pub.kind === "reset" && <ResetPage token={pub.token} goSignIn={toSignIn} />}
        {pub.kind === "terms" && <TermsPage back={() => window.history.back()} />}
        {pub.kind === "privacy" && <PrivacyPage back={() => window.history.back()} />}
      </div>
    );
  }
  if (pub?.kind === "invite") {
    const token = pub.token;
    sessionStorageSet("sg_invite", token);
    if (!user && loginHint) return <LoginPage config={cfg} onLogin={onLogin} hint={loginHint} langBtn={langBtn} />;
    return (
      <div className="shell public">
        <div className="public-lang">{langBtn}</div>
        <InvitePage token={token} user={user}
          onJoined={async () => { sessionStorageDel("sg_invite"); setLoginHint(null); const u = await refreshUser(); go(u?.onboarded ? "startup" : "profile"); }}
          goSignUp={(email) => setLoginHint({ tab: "signup", email, invite: token })}
          goSignIn={(email) => setLoginHint({ tab: "signin", email, invite: token })} />
      </div>
    );
  }
  if (!user) return <LoginPage config={cfg} onLogin={onLogin} hint={loginHint} langBtn={langBtn} />;

  const isAdmin = user.role === "admin";
  const ws = user.workspace ?? null;
  const wsAdmin = ws?.role === "admin" || ws?.role === "super";
  // new accounts create a workspace, then answer the startup questions first; they can skip and come back later
  const skipped = sessionStorageGet("sg_skip_onboarding");
  let shown: Page = page;
  // the super admin's own pages work without a startup workspace
  if (!ws && !["account", "newws"].includes(page) && !(isAdmin && ADMIN.some((a) => a.key === page))) shown = "newws";
  else if (ws && !user.onboarded && !skipped && !["account", "newws", "plans", "team"].includes(page)
    && !(isAdmin && ADMIN.some((a) => a.key === page))) shown = "profile";
  if (ADMIN.some((a) => a.key === shown) && shown !== "quality" && !isAdmin) shown = "ask";
  if ((ORG_ONLY.has(shown) || shown === "quality") && !wsAdmin && !isAdmin) shown = "startup";
  // the super admin reaches the organization pages from the Super admin menu; an org admin from Admin
  const orgMenu = ORG.filter((o) => !(isAdmin && o.key === "quality"));

  const ready = health?.providers.filter((p) => p.provider !== "offline" && p.status === "ready").map((p) => p.provider) ?? [];

  return (
    <div className="shell">
      <header className="topbar" ref={menuRef}>
        <div className="brand" onClick={() => go(ws ? "startup" : "ask")}><img src="/logo.svg" alt="StartupGauge" /><span className="brand-name">Startup<b>Gauge</b></span></div>
        {ws && (
          <div className="dropdown">
            <button className="ws-btn" onClick={() => setMenu(menu === "ws" ? "" : "ws")} title="Switch workspace">
              <span className="ws-name" data-no-translate>{ws.name}</span> <Icon name="chevron" size={14} />
            </button>
            {menu === "ws" && (
              <div className="dropdown-menu" style={{ left: 0, right: "auto" }}>
                <div className="who"><b>{t("Workspaces")}</b>{t("Your role here: {role}", { role: t(ws.role === "super" ? "Super admin (read only)" : ws.role === "admin" ? "Admin" : "Member") })}</div>
                {(user.workspaces ?? []).map((w) => (
                  <button key={w.id} onClick={() => switchWs(w.id)} className={w.id === ws.id ? "cur" : ""}>
                    <Icon name={w.id === ws.id ? "check" : "target"} size={16} /><span data-no-translate>{w.name}</span></button>))}
                <div className="sep" />
                <button onClick={() => go("newws")}><Icon name="plus" size={16} />Create workspace</button>
              </div>
            )}
          </div>
        )}
        <nav className="topnav">
          {MAIN.map((n) => (
            <button key={n.key} className={shown === n.key ? "on" : ""} onClick={() => go(n.key)} title={n.label}>
              <Icon name={n.icon} size={16} /> <span className="nav-label">{n.label}</span>
            </button>
          ))}
          {ws && wsAdmin && (
            <div className="dropdown">
              <button className={ORG_ONLY.has(shown) || shown === "team" || (!isAdmin && shown === "quality") ? "on" : ""}
                onClick={() => setMenu(menu === "org" ? "" : "org")} title="Admin">
                <Icon name="shield" size={16} /> <span className="nav-label">Admin</span> <Icon name="chevron" size={14} />
              </button>
              {menu === "org" && (
                <div className="dropdown-menu" style={{ left: 0, right: "auto" }}>
                  {orgMenu.map((a) => <button key={a.key} onClick={() => go(a.key)}><Icon name={a.icon} size={16} />{a.label}</button>)}
                </div>
              )}
            </div>
          )}
          {isAdmin && (
            <div className="dropdown">
              <button className={ADMIN.some((a) => a.key === shown) ? "on" : ""} onClick={() => setMenu(menu === "admin" ? "" : "admin")} title="Super admin">
                <Icon name="lock" size={16} /> <span className="nav-label">Super admin</span> <Icon name="chevron" size={14} />
              </button>
              {menu === "admin" && (
                <div className="dropdown-menu" style={{ left: 0, right: "auto" }}>
                  {ADMIN.map((a) => <button key={a.key} onClick={() => go(a.key)}><Icon name={a.icon} size={16} />{a.label}</button>)}
                </div>
              )}
            </div>
          )}
        </nav>
        <div className="top-right">
          <span className="status-pill" title="Knowledge base and AI status">
            <span className="dot" style={{ background: health ? (ready.length ? "#3cc4b4" : "#f5a524") : "#c2453d" }} />
            {health ? t("{n} documents, {ai}", { n: health.index.documents, ai: ready.length ? `AI: ${ready.join(", ")}` : t("offline mode") }) : t("Server not reachable")}
          </span>
          {langBtn}
          <div className="dropdown">
            <button className="menu-btn" onClick={() => setMenu(menu === "user" ? "" : "user")} style={{ padding: 4 }}>
              {user.picture ? <img className="avatar" src={user.picture} alt="" referrerPolicy="no-referrer" />
                : <span className="avatar">{initials(user.name)}</span>}
            </button>
            {menu === "user" && (
              <div className="dropdown-menu">
                <div className="who" data-no-translate><b>{user.name}</b>{user.email.endsWith(".local") ? t("Demo account") : user.email}</div>
                <div className="sep" />
                <button onClick={() => go("profile")}><Icon name="target" size={16} />Edit startup profile</button>
                {ws && !wsAdmin && <button onClick={() => go("team")}><Icon name="user" size={16} />Team</button>}
                <button onClick={() => go("account")}><Icon name="lock" size={16} />Account and privacy</button>
                <div className="sep" />
                <form onSubmit={(e) => { e.preventDefault(); logout(); }} method="post" style={{ margin: 0 }}>
                  <button type="submit"><Icon name="out" size={16} />Sign out</button>
                </form>
              </div>
            )}
          </div>
        </div>
      </header>
      {ws && !user.onboarded && shown !== "profile" && shown !== "newws" && (
        <div className="banner top-banner">{t("Finish your profile to get recommendations.")}
          <button className="btn sm" onClick={() => go("profile")}>{t("Finish profile")}</button></div>
      )}
      <main className="content">
        {shown === "newws" && <CreateWorkspacePage user={user} onCreated={async () => { const u = await refreshUser(); go(u?.onboarded ? "startup" : "profile"); }} />}
        {shown === "ask" && <AskPage key={user.workspace?.id ?? ""} user={user} pending={pending} clearPending={() => setPending(null)} go={go} />}
        {shown === "startup" && <StartupPage go={go} askAbout={askAbout} />}
        {shown === "guides" && <GuidesPage askAbout={askAbout} />}
        {shown === "files" && <FilesPage canUpload={ws?.role !== "super"} />}
        {shown === "team" && <TeamPage user={user} onChanged={refreshUser} />}
        {shown === "plans" && <PlansPage onChanged={refreshUser} />}
        {shown === "wsettings" && <WorkspaceSettingsPage onChanged={refreshUser} onDeleted={async () => { const u = await refreshUser(); go(u?.workspace ? "startup" : "newws"); }} />}
        {shown === "analytics" && <AnalyticsPage />}
        {shown === "profile" && (
          <OnboardingPage key={ws?.id} firstTime={!user.onboarded}
            onDone={() => { refreshUser(); go("startup"); }}
            onSkip={() => { sessionStorageSet("sg_skip_onboarding", "1"); go("ask"); }} />
        )}
        {shown === "account" && <AccountPage user={user} onChanged={setUser} onDeleted={() => { if (user.provider === "google") googleForget(user.email); else googleSignOut(); setUser(null); go("ask"); }} />}
        {shown === "console" && <ConsolePage openPage={go} openWorkspace={switchWs} />}
        {shown === "docs" && <KnowledgePage />}
        {shown === "eval" && <EvaluationPage />}
        {shown === "experiments" && <ExperimentsPage />}
        {shown === "system" && <SystemPage />}
        {shown === "users" && <UsersPage me={user.id} />}
        {shown === "quality" && <QualityPage />}
        {shown === "health" && <HealthPage go={go} />}
        {shown === "lab" && <LabPage />}
      </main>
      <footer className="foot muted small">
        {t("StartupGauge gives guidance, not legal advice.")} <a href="#/terms">{t("Terms")}</a> · <a href="#/privacy">{t("Privacy")}</a>
      </footer>
    </div>
  );
}

function sessionStorageGet(k: string): string | null {
  try { return sessionStorage.getItem(k); } catch { return null; }
}
function sessionStorageSet(k: string, v: string) {
  try { sessionStorage.setItem(k, v); } catch { /* storage blocked */ }
}
function sessionStorageDel(k: string) {
  try { sessionStorage.removeItem(k); } catch { /* storage blocked */ }
}
