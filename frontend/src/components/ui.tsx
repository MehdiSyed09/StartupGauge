import React from "react";

export const DOMAIN_LABEL: Record<string, string> = {
  legal: "Legal", tax: "Tax", digital: "Digital & Data", standards: "Standards",
  marketing: "Marketing", funding: "Funding", org: "Your organization",
};

/** soft: a quiet label with a coloured dot, for places where the agent is not the point. */
export function DomainChip({ domain, label, soft }: { domain: string; label?: string; soft?: boolean }) {
  const colour = `var(--d-${domain}, var(--navy))`;
  if (soft) return <span className="chip soft"><i className="dot" style={{ background: colour }} /><span>{label ?? DOMAIN_LABEL[domain] ?? domain}</span></span>;
  return (
    <span className="chip dom" style={{ background: colour }}>
      {label ?? DOMAIN_LABEL[domain] ?? domain}
    </span>
  );
}

const ROUTE_LABELS = ["Greeting", "Out of scope", "Live data", "Not allowed", "Library", "Blocked"];

export function ConfidenceBadge({ label, value }: { label: string; value: number }) {
  if (ROUTE_LABELS.includes(label)) return <span className="badge b-route" title="Query routing: what kind of message this is">{label}</span>;
  const cls = label === "Not found" ? "b-Not" : label === "Partly answered" ? "b-Medium" : `b-${label}`;
  return (
    <span className={`badge ${cls}`} title="Confidence combines how strong the sources are, how many sentences the verifier could match to a source, and citation coverage">
      {label === "Not found" ? "Not in documents" : label === "Partly answered" ? label : `${label} confidence · ${Math.round(value * 100)}%`}
    </span>
  );
}

export function Metric({ k, v, hint, fmt = "pct" }: { k: string; v: number | null | undefined; hint?: string; fmt?: "pct" | "ms" | "num" }) {
  const shown = v === null || v === undefined ? "Not run"
    : fmt === "pct" ? `${Math.round(v * 100)}%` : fmt === "ms" ? `${Math.round(v)} ms` : String(v);
  return (
    <div className="metric">
      <div className="k">{k}</div>
      <div className="v">{shown}</div>
      {hint && <div className="h">{hint}</div>}
    </div>
  );
}

export function Bar({ value }: { value: number }) {
  return <div className="bar"><i style={{ width: `${Math.max(2, Math.min(100, value * 100))}%` }} /></div>;
}

const P: Record<string, React.ReactNode> = {
  ask: <><path d="M4 5h16v10H8l-4 4z" /><path d="M8 9h8M8 12h5" /></>,
  docs: <><path d="M6 3h9l4 4v14H6z" /><path d="M15 3v4h4M9 12h7M9 16h7" /></>,
  eval: <><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>,
  system: <><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></>,
  send: <><path d="M4 12 20 4l-6 16-3-7z" /></>,
  up: <><path d="M7 11v9H4v-9zM7 11l4-8c1.5 0 2.5 1 2.5 2.5V9H19a2 2 0 0 1 2 2.3l-1.2 6.6A2 2 0 0 1 17.8 20H7" /></>,
  down: <><path d="M17 13V4h3v9zM17 13l-4 8c-1.5 0-2.5-1-2.5-2.5V15H5a2 2 0 0 1-2-2.3l1.2-6.6A2 2 0 0 1 6.2 4H17" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" /></>,
  upload: <><path d="M12 16V4M7 9l5-5 5 5M4 20h16" /></>,
  play: <><path d="M7 4l13 8-13 8z" /></>,
  home: <><path d="M3 11 12 4l9 7" /><path d="M5 10v10h14V10" /></>,
  book: <><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z" /><path d="M8 7h7" /></>,
  check: <><path d="M5 12l4 4 10-10" /></>,
  shield: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" /></>,
  coin: <><circle cx="12" cy="12" r="8" /><path d="M12 7v10M9.5 9.5h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4" /></>,
  deck: <><rect x="3" y="4" width="18" height="12" rx="2" /><path d="M12 16v4M8 20h8" /></>,
  chat: <><path d="M21 12a8 8 0 0 1-12 7l-5 1 1-4a8 8 0 1 1 16-4z" /></>,
  plus: <><path d="M12 5v14M5 12h14" /></>,
  trash: <><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></>,
  chevron: <><path d="M6 9l6 6 6-6" /></>,
  flask: <><path d="M9 3h6M10 3v6L4 19a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2l-6-10V3" /></>,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></>,
  out: <><path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11" /></>,
  target: <><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="4" /><circle cx="12" cy="12" r="1" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></>,
  globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" /></>,
  moon: <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
  refresh: <><path d="M20 11a8 8 0 1 0-2.3 5.7" /><path d="M20 4v7h-7" /></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  copy: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a1 1 0 0 1 1-1h9" /></>,
  pulse: <path d="M3 12h4l3-8 4 16 3-8h4" />,
  layers: <><path d="M12 3 3 8l9 5 9-5z" /><path d="M3 13l9 5 9-5" /></>,
  download: <><path d="M12 4v11M7 10l5 5 5-5M5 20h14" /></>,
};

export function Icon({ name, size = 18 }: { name: keyof typeof P | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {P[name]}
    </svg>
  );
}

export function Spinner() {
  return <span className="spin" />;
}
