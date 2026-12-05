// Module 1 charts (no chart library): a column chart for counts over time and horizontal bars.
export function Columns({ labels, values, height = 180, color = "var(--chart-1)" }: { labels: string[]; values: number[]; height?: number; color?: string }) {
  const W = 640, H = height, L = 30, B = 22, T = 8;
  const max = Math.max(1, ...values);
  const step = (W - L) / Math.max(1, values.length);
  const y = (v: number) => T + (1 - v / max) * (H - T - B);
  const ticks = [0, Math.ceil(max / 2), max];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", direction: "ltr" }} role="img">
      {ticks.map((g) => <g key={g}><line x1={L} x2={W} y1={y(g)} y2={y(g)} style={{ stroke: "var(--chart-grid)" }} />
        <text x={L - 5} y={y(g) + 4} fontSize="11.5" textAnchor="end" style={{ fill: "var(--chart-axis)" }}>{g}</text></g>)}
      {values.map((v, i) => (
        <g key={i}>
          <rect x={L + i * step + step * 0.15} y={y(v)} width={step * 0.7} height={Math.max(0, H - B - y(v))} rx={2} style={{ fill: color }}>
            <title>{`${labels[i]}: ${v}`}</title>
          </rect>
          {(i % Math.ceil(values.length / 8) === 0) && <text x={L + i * step + step / 2} y={H - 6} fontSize="11" textAnchor="middle" style={{ fill: "var(--chart-axis)" }}>{labels[i].slice(5)}</text>}
        </g>
      ))}
    </svg>
  );
}

export function HBars({ rows }: { rows: { label: string; value: number; max?: number }[] }) {
  const top = Math.max(1, ...rows.map((r) => r.max ?? r.value));
  return (
    <div className="hbars">
      {rows.map((r) => (
        <div key={r.label} className="hbar">
          <span className="lbl">{r.label}</span>
          <div className="bar"><i style={{ width: `${Math.min(100, (r.value / (r.max || top)) * 100)}%`,
            background: r.max && r.value >= r.max ? "var(--red)" : undefined }} /></div>
          <span className="num">{r.max ? `${r.value} / ${r.max}` : r.value}</span>
        </div>
      ))}
    </div>
  );
}
