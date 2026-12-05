import React from "react";

/**
 * Tiny, safe Markdown renderer for answers: paragraphs, bullet / numbered lists, **bold**, *italic*,
 * and citation markers like [2] turned into clickable chips. No HTML is ever injected.
 */
export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  const blocks = text.replace(/\r/g, "").split(/\n{2,}/);
  return (
    <>
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const isList = lines.length > 0 && lines.every((l) => /^\s*([-*•]|\d+\.)\s+/.test(l));
        if (isList) {
          const ordered = /^\s*\d+\./.test(lines[0]);
          const items = lines.map((l, i) => <li key={i}>{inline(l.replace(/^\s*([-*•]|\d+\.)\s+/, ""), onCite)}</li>);
          return ordered ? <ol key={bi}>{items}</ol> : <ul key={bi}>{items}</ul>;
        }
        // a block that starts with text then has bullets
        const firstBullet = lines.findIndex((l) => /^\s*([-*•])\s+/.test(l));
        if (firstBullet > 0) {
          return (
            <div key={bi}>
              <p>{inline(lines.slice(0, firstBullet).join(" "), onCite)}</p>
              <ul>{lines.slice(firstBullet).map((l, i) => <li key={i}>{inline(l.replace(/^\s*[-*•]\s+/, ""), onCite)}</li>)}</ul>
            </div>
          );
        }
        const h = /^#{1,4}\s+(.*)$/.exec(lines[0] ?? "");
        if (h && lines.length === 1) return <h3 key={bi}>{inline(h[1], onCite)}</h3>;
        return <p key={bi}>{lines.map((l, i) => <React.Fragment key={i}>{i > 0 && <br />}{inline(l, onCite)}</React.Fragment>)}</p>;
      })}
    </>
  );
}

function inline(s: string, onCite?: (n: number) => void): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[\d+\](?:\s*\[\d+\])*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(<strong key={k++}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith("*")) out.push(<em key={k++}>{t.slice(1, -1)}</em>);
    else {
      for (const n of t.match(/\d+/g) ?? []) {
        out.push(
          <button key={k++} className="cite" title={`Show source ${n}`} onClick={() => onCite?.(Number(n))}>{n}</button>,
        );
      }
    }
    last = m.index + t.length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}
