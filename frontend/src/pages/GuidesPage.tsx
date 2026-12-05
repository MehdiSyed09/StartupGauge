import { useEffect, useState } from "react";
import { api } from "../api";
import { Icon } from "../components/ui";
import type { ProfileResponse } from "../types";

interface Guide { key: string; icon: string; title: string; intro: string; steps: { h: string; t: string }[]; ask: string[] }

// Plain-language overviews. Every "Ask" button sends a question to the agents, which answer from the documents with sources.
const GUIDES: Guide[] = [
  {
    key: "investors", icon: "coin", title: "How to find investors in Pakistan",
    intro: "Most early money in Pakistan comes from your own savings, friends and family, grants and incubators, then angel investors, then venture capital funds. Match the source to your stage.",
    steps: [
      { h: "Start with programmes that fit your stage", t: "Idea and early stage startups usually begin with university incubators, the National Incubation Centres, competitions and grants. They give mentoring and small amounts of money, often without taking shares." },
      { h: "Check government schemes", t: "Look at the Pakistan Startup Fund, SMEDA support and the Special Technology Zones incentives. Ask StartupGauge what each one offers and who qualifies." },
      { h: "Build a list of angels and funds", t: "Make a list of local angel networks and venture capital funds that invest in your sector and stage. Read what they have funded before and contact the ones that fit." },
      { h: "Get warm introductions", t: "A short introduction from a founder they funded, a mentor or an incubator manager works far better than a cold email." },
      { h: "Prepare your company before you raise", t: "Investors buy shares, so most will want a private limited company with clean records, a clear cap table and signed founder agreements." },
    ],
    ask: ["How much funding can the Pakistan Startup Fund provide?", "What does SMEDA do for small businesses?",
      "Can a foreign investor own shares in a Pakistani startup?", "What should a founder know before raising a seed round?"],
  },
  {
    key: "pitch", icon: "deck", title: "How to build a pitch deck",
    intro: "A seed deck is short: about ten slides that an investor can understand in a few minutes, even without you in the room.",
    steps: [
      { h: "Problem", t: "Who has the problem, how painful it is, and how they deal with it today." },
      { h: "Solution", t: "What you built and why it is better. One screenshot or photo is worth a paragraph." },
      { h: "Traction", t: "Your best numbers: users, revenue, growth per month, pilots, letters of intent. Put the strongest number near the start." },
      { h: "Market", t: "How many customers could pay for this in Pakistan and abroad, and how you worked it out (bottom up, not a big report figure)." },
      { h: "Business model", t: "How you make money, the price, and what one customer is worth compared with what it costs to get them." },
      { h: "Competition and insight", t: "Who else solves this and what you know that they do not." },
      { h: "Team", t: "Why your team is the one to win: relevant experience, what each founder does." },
      { h: "The ask", t: "How much you are raising, what it will achieve (milestones), and how long it lasts." },
    ],
    ask: ["What slides should a seed pitch deck have?", "How should I present traction in a pitch deck?",
      "What mistakes should founders avoid in a pitch deck?"],
  },
  {
    key: "questions", icon: "chat", title: "Questions investors ask, and how to answer",
    intro: "Investors ask the same core questions. Short, honest answers with numbers build trust faster than long speeches.",
    steps: [
      { h: "What do you do?", t: "One sentence a stranger understands: who you serve, what you do for them, and the result." },
      { h: "How big can this get?", t: "Give your market size and show how you calculated it from number of customers times price." },
      { h: "What traction do you have?", t: "Lead with real numbers and growth rate. If you are early, show customer interviews, pilots or a waiting list." },
      { h: "Who are your competitors?", t: "Never say you have none. Name them, and explain clearly why customers will choose you." },
      { h: "How will you use the money?", t: "Break it down: hiring, product, marketing, and the milestone it gets you to before the next raise." },
      { h: "Is your company in order?", t: "Expect questions about registration, shareholding, tax registration and any licences your product needs. Your checklist on My startup covers these." },
    ],
    ask: ["What questions will investors ask me, and how should I answer them?", "What legal documents do investors check before investing?"],
  },
  {
    key: "market", icon: "globe", title: "Market research and growth",
    intro: "Use official reports for market size and trends, then talk to customers to test your own numbers.",
    steps: [
      { h: "Use official data first", t: "Reports from the State Bank, PTA, PSEB and SMEDA give reliable figures on internet use, digital payments and IT exports." },
      { h: "Talk to twenty customers", t: "Interviews tell you what reports cannot: what people pay for today and why they would switch." },
      { h: "Follow the marketing rules", t: "Advertising claims, prices and refund terms must follow consumer protection law, and online selling has its own rules." },
    ],
    ask: ["What do reports say about IT exports from Pakistan?", "What rules apply to advertising and online selling?",
      "What does consumer protection law say about refunds?"],
  },
];

export function GuidesPage({ askAbout }: { askAbout: (q: string) => void }) {
  const [open, setOpen] = useState("investors");
  const [p, setP] = useState<ProfileResponse | null>(null);
  useEffect(() => { api.get<ProfileResponse>("/api/profile").then(setP).catch(() => {}); }, []);
  const g = GUIDES.find((x) => x.key === open)!;
  const tailored = p?.recommended.filter((r) => /invest|pitch|market|fund|raise/i.test(r.question)) ?? [];

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Guides</h1><p>Practical overviews for founders. For anything legal or financial, press Ask and the agents answer from the documents with sources.</p></div>
      </div>
      <div className="settings-grid">
        <div className="side-tabs">
          {GUIDES.map((x) => (
            <button key={x.key} className={open === x.key ? "on" : ""} onClick={() => setOpen(x.key)}>
              <Icon name={x.icon} size={16} /><span>{x.title.replace("How to ", "").replace(/^./, (c) => c.toUpperCase())}</span>
            </button>
          ))}
        </div>
        <div className="card">
          <h2>{g.title}</h2>
          <p className="muted">{g.intro}</p>
          <ol style={{ paddingLeft: 20 }}>
            {g.steps.map((s) => <li key={s.h} style={{ marginBottom: 10 }}><b>{s.h}.</b> {s.t}</li>)}
          </ol>
          <h3>Ask with sources</h3>
          <div className="q-list">
            {g.ask.map((q) => <button key={q} className="q-item" onClick={() => askAbout(q)}><b>{q}</b><span>Answered from the documents</span></button>)}
            {tailored.filter((r) => !g.ask.includes(r.question)).slice(0, 3).map((r) => (
              <button key={r.question} className="q-item" onClick={() => askAbout(r.question)}><b>{r.question}</b><span>Suggested for your startup</span></button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
