import React from "react";

/**
 * Tiny, safe Markdown renderer for answers: paragraphs, bullet / numbered lists, tables, **bold**, *italic*,
 * and citation markers like [2] turned into clickable chips. No HTML is ever injected.
 */
export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  // a table that follows its sentence without an empty line still becomes a table
  const blocks = text.replace(/\r/g, "").replace(/^([^|\n].*)\n(?=\s*\|)/gm, "$1\n\n").split(/\n{2,}/);
  return (
    <>
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        if (lines.length > 1 && lines.every((l) => l.trim().startsWith("|")) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[1])) return <Table key={bi} lines={lines} onCite={onCite} />;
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

function Table({ lines, onCite }: { lines: string[]; onCite?: (n: number) => void }) {
  const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  const [head, , ...rows] = lines.map(cells);
  return (
    <div className="table-scroll"><table className="md-table">
      <thead><tr>{head.map((c, i) => <th key={i}>{inline(c, onCite)}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{inline(c, onCite)}</td>)}</tr>)}</tbody>
    </table></div>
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
