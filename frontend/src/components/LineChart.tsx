// Minimal SVG line chart (no chart library needed). Values are 0..1 shares.
const COLORS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"];

export function LineChart({ labels, series, height = 200 }: {
  labels: string[]; series: { name: string; values: (number | null)[] }[]; height?: number;
}) {
  const W = 640, H = height, L = 36, R = 12, T = 12, B = 26;
  const n = labels.length;
  const x = (i: number) => (n <= 1 ? L + (W - L - R) / 2 : L + (i * (W - L - R)) / (n - 1));
  const y = (v: number) => T + (1 - v) * (H - T - B);
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto" }} role="img" aria-label="Evaluation trend">
        {[0, 0.25, 0.5, 0.75, 1].map((g) => (
          <g key={g}>
            <line x1={L} x2={W - R} y1={y(g)} y2={y(g)} style={{ stroke: "var(--chart-grid)" }} />
            <text x={L - 6} y={y(g) + 4} fontSize="11.5" textAnchor="end" style={{ fill: "var(--chart-axis)" }}>{Math.round(g * 100)}%</text>
          </g>
        ))}
        {labels.map((l, i) => (
          <text key={i} x={x(i)} y={H - 8} fontSize="11.5" textAnchor="middle" style={{ fill: "var(--chart-axis)" }}>{l}</text>
        ))}
        {series.map((s, si) => {
          const pts = s.values.map((v, i) => (v === null ? null : [x(i), y(v)] as const)).filter(Boolean) as (readonly [number, number])[];
          return (
            <g key={s.name}>
              {pts.length > 1 && <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" style={{ stroke: COLORS[si % COLORS.length] }} strokeWidth={2.4} />}
              {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={3.5} style={{ fill: COLORS[si % COLORS.length] }} />)}
            </g>
          );
        })}
      </svg>
      <div className="row small" style={{ justifyContent: "center", gap: 16 }}>
        {series.map((s, si) => (
          <span key={s.name}><span className="dot" style={{ background: COLORS[si % COLORS.length] }} />{s.name}</span>
        ))}
      </div>
    </div>
  );
}
