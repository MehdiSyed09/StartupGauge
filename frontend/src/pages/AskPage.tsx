import { useCallback, useEffect, useRef, useState } from "react";
import { t } from "../lib/i18n";
import { api, askStream, newRequestId } from "../api";
import type { Page } from "../App";
import type { User } from "../auth";
import { AnswerCard } from "../components/AnswerCard";
import { DomainChip, Icon, Spinner } from "../components/ui";
import { timeAgo } from "../lib/format.js";
import type { Agent, AnswerResult, ConversationRow, ProfileResponse, StageEvent } from "../types";

interface Turn { id: string; q: string; stages: StageEvent[]; result?: AnswerResult; text?: string; error?: string }

const STAGE_LABEL: Record<string, string> = {
  cache: "Checking past answers", translate: "Translating the question", route: "Choosing specialist agents",
  retrieve: "Searching the documents", generate: "Agents writing the answer", synthesize: "Merging the agents' answers",
  verify: "Fact-checking every sentence", reconnect: "Reconnecting",
};

const EXAMPLES = [
  "Within how many days must a company notify the registrar of its registered office?",
  "What is the punishment for unauthorized access to data under PECA?",
  "How much funding can the Pakistan Startup Fund provide?",
  "Is an electronic signature legally valid in Pakistan?",
  "What tax incentives do Special Technology Zones give?",
  "کمپنی رجسٹر کرنے کے لیے کیا ضروری ہے؟",
];

export function AskPage({ user, pending, clearPending, go }: { user: User; pending: string | null; clearPending: () => void; go: (p: Page) => void }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [convs, setConvs] = useState<ConversationRow[]>([]);
  const [cid, setCid] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"auto" | "offline">("auto");
  const [useProfile, setUseProfile] = useState(true);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const cidRef = useRef<string | null>(null);

  const loadConvs = useCallback(() => api.get<ConversationRow[]>("/api/conversations").then(setConvs).catch(() => {}), []);
  useEffect(() => {
    api.get<Agent[]>("/api/agents").then(setAgents).catch(() => {});
    api.get<ProfileResponse>("/api/profile").then(setProfile).catch(() => {});
    loadConvs();
  }, [loadConvs]);
  useEffect(() => { if (turns.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  const ask = useCallback(async (q: string) => {
    q = q.trim();
    if (!q || busy) return;
    const id = newRequestId();
    setTurns((ts) => [...ts, { id, q, stages: [] }]);
    setInput("");
    setBusy(true);
    const upd = (fn: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === id ? fn(t) : t)));
    try {
      const result = await askStream(
        { question: q, mode, request_id: id, conversation_id: cidRef.current, use_profile: useProfile },
        (e) => upd((t) => ({ ...t, stages: [...t.stages.filter((s) => s.stage !== e.stage), e] })),
        undefined,
        (newId) => { cidRef.current = newId; setCid(newId); },
      );
      if (result.conversation_id) { cidRef.current = result.conversation_id; setCid(result.conversation_id); }
      upd((t) => ({ ...t, result }));
      loadConvs();
    } catch (e) {
      upd((t) => ({ ...t, error: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }, [busy, mode, useProfile, loadConvs]);

  useEffect(() => {
    if (pending && !busy) { newChat(); setTimeout(() => ask(pending), 0); clearPending(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending]);

  const newChat = () => { cidRef.current = null; setCid(null); setTurns([]); };
  const open = async (id: string) => {
    if (busy) return;
    const c = await api.get<{ messages: { role: string; content: string; result?: AnswerResult }[] }>(`/api/conversations/${id}`);
    const ts: Turn[] = [];
    for (const m of c.messages) {
      if (m.role === "user") ts.push({ id: `${id}-${ts.length}`, q: m.content, stages: [] });
      else if (ts.length) { ts[ts.length - 1].result = m.result; ts[ts.length - 1].text = m.content; }
    }
    cidRef.current = id; setCid(id); setTurns(ts);
  };
  const remove = async (id: string) => {
    await api.del(`/api/conversations/${id}`).catch(() => null);
    if (id === cid) newChat();
    loadConvs();
  };

  const hasProfile = !!profile?.completed;

  return (
    <div className="ask-layout">
      <aside className="chats">
        <div className="chats-head"><button className="btn block" onClick={newChat}><Icon name="plus" size={16} /> New chat</button></div>
        <div className="chats-list">
          {convs.length === 0 && <p className="muted small" style={{ padding: "4px 12px" }}>Your chats appear here.</p>}
          {convs.map((c) => (
            <div key={c.id} className="chat-row">
              <button className={`chat-item ${c.id === cid ? "on" : ""}`} onClick={() => open(c.id)} title={c.title}>
                <div className="t">{c.title}</div><div className="d">{timeAgo(c.updated_at)}</div>
              </button>
              <button className="chat-del" title="Delete chat" onClick={() => remove(c.id)}><Icon name="trash" size={14} /></button>
            </div>
          ))}
        </div>
        <div className="chats-foot">Chats remember the last few messages, so you can ask follow-up questions.</div>
      </aside>

      <section className="ask-main">
        <div className="ask-inner">
          {hasProfile ? (
            <div className="profile-strip">
              <Icon name="target" size={16} />
              <span>Answers are tailored to <b>{(profile!.answers.startup_name as string) || "your startup"}</b> ({profile!.derived?.segment})</span>
              <span className="spacer" />
              <button className="btn ghost sm" onClick={() => go("profile")}>Edit</button>
            </div>
          ) : (
            <div className="profile-strip">
              <Icon name="target" size={16} /><span>Fill in your startup profile (four short steps) and every answer will be tailored to you.</span>
              <span className="spacer" /><button className="btn sm" onClick={() => go("profile")}>Set up profile</button>
            </div>
          )}

          {turns.length === 0 && (
            <div className="hero">
              <h1>{t("Hi {name}, what would you like to know?", { name: user.name.split(" ")[0] })}</h1>
              <p className="muted">{agents.some((a) => a.key === "org")
                ? t("Answers come from your organization's own documents and from Pakistani laws, regulator guides, standards and startup resources. Every fact shows its source.")
                : t("Answers come from Pakistani laws, regulator guides, standards and startup resources. Every fact shows its source.")}</p>
              <div className="agents-strip">
                {agents.map((a) => (
                  <div key={a.key} className="agent-mini">
                    <b><DomainChip domain={a.key} label={a.name} /></b>
                    <span className="muted">{t(a.documents === 1 ? (a.passages === 1 ? "1 document, 1 passage" : "1 document, {p} passages")
                      : "{d} documents, {p} passages", { d: a.documents, p: a.passages.toLocaleString() })}</span>
                  </div>
                ))}
              </div>
              <div className="examples" style={{ justifyContent: "center" }}>
                {(profile?.recommended?.length ? profile.recommended.slice(0, 4).map((r) => r.question) : EXAMPLES).map((e) => (
                  <button key={e} className="example" onClick={() => ask(e)}>{e}</button>
                ))}
              </div>
            </div>
          )}

          <div className="chat">
            {turns.map((t) => (
              <div key={t.id} className="chat">
                <div className="q-bubble" dir="auto">{t.q}</div>
                {t.result ? <AnswerCard r={t.result} admin={user.role === "admin"} tech={user.role === "admin"} onAsk={ask} /> : t.text ? <div className="card small" style={{ whiteSpace: "pre-wrap" }}>{t.text}</div> : t.error ? (
                  <div className="err">Something went wrong: {t.error}. <button className="btn sm" onClick={() => ask(t.q)}>Try again</button></div>
                ) : (
                  <div className="card">
                    <div className="stages">
                      {t.stages.length === 0 && <div className="stage"><Spinner /> Starting</div>}
                      {t.stages.map((s, i) => (
                        <div key={s.stage} className={`stage ${i < t.stages.length - 1 ? "done" : ""}`}>
                          {i < t.stages.length - 1 ? <span className="ok"><Icon name="check" size={14} /></span> : <Spinner />}
                          <span>{STAGE_LABEL[s.stage] ?? s.stage}</span>
                          {s.detail && <span className="muted small">{s.detail}</span>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ))}
            <div ref={endRef} />
          </div>

          <div className="composer">
            <div className="composer-opts">
              <select value={mode} onChange={(e) => setMode(e.target.value as "auto" | "offline")}
                title="AI: Gemini, then Groq, then the local model, then offline extracts. Offline: exact extracts only.">
                <option value="auto">Answer with AI</option>
                <option value="offline">Exact extracts only (no AI)</option>
              </select>
              {hasProfile && (
                <label><input type="checkbox" checked={useProfile} onChange={(e) => setUseProfile(e.target.checked)} /> Tailor to my startup</label>
              )}
            </div>
            <div className="composer-box">
              <textarea rows={1} dir="auto" value={input} maxLength={1000} placeholder="Ask about laws, taxes, standards, marketing or funding, in English or Urdu"
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input); } }} />
              <button className="btn" disabled={busy || !input.trim()} onClick={() => ask(input)}><Icon name="send" size={16} /> Ask</button>
            </div>
            <p className="muted small" style={{ textAlign: "center", margin: "8px 0 0" }}>
              StartupGauge explains what the documents say. It is not formal legal or tax advice.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
