/* Lightweight, dependency-free SVG charts (sparkline, bars, donut).
 * Keeps the dashboard useful without pulling in a charting library. */

import { palette } from "../theme";

function niceMax(values: number[]): number {
  const max = Math.max(...values, 1);
  const magnitude = Math.pow(10, Math.floor(Math.log10(max)));
  const normalized = max / magnitude;
  const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return step * magnitude;
}

/** Inline line/area sparkline. */
export function Sparkline({
  values,
  width = 160,
  height = 44,
  color = palette.primary,
}: {
  values: number[];
  width?: number;
  height?: number;
  color?: string;
}) {
  if (values.length === 0) return <span style={{ color: "#8d8d8d", fontSize: 12 }}>—</span>;
  if (values.length === 1) values = [values[0], values[0]];
  const max = niceMax(values);
  const min = 0;
  const range = max - min || 1;
  const stepX = width / (values.length - 1);
  const pts = values.map((v, i) => {
    const x = i * stepX;
    const y = height - 2 - ((v - min) / range) * (height - 6);
    return [x, y] as const;
  });
  const line = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;
  const last = pts[pts.length - 1];
  return (
    <svg width={width} height={height} role="img" aria-label="sparkline" style={{ display: "block" }}>
      <path d={area} fill={color} opacity={0.08} />
      <path d={line} fill="none" stroke={color} strokeWidth={1.6} />
      <circle cx={last[0]} cy={last[1]} r={2.4} fill={color} />
    </svg>
  );
}

/** Mini bar series (e.g. messages per day). */
export function MiniBars({
  values,
  width = 240,
  height = 60,
  color = palette.primary,
}: {
  values: number[];
  width?: number;
  height?: number;
  color?: string;
}) {
  if (values.length === 0) return <span style={{ color: "#8d8d8d", fontSize: 12 }}>—</span>;
  const max = niceMax(values);
  const gap = 2;
  const barW = Math.max(2, (width - gap * (values.length - 1)) / values.length);
  return (
    <svg width={width} height={height} role="img" aria-label="bars" style={{ display: "block" }}>
      {values.map((v, i) => {
        const h = Math.max(2, (v / max) * (height - 4));
        return (
          <rect
            key={i}
            x={i * (barW + gap)}
            y={height - h}
            width={barW}
            height={h}
            fill={color}
            opacity={0.85}
          />
        );
      })}
    </svg>
  );
}

export interface DonutSegment {
  label: string;
  value: number;
  color: string;
}

/** Donut chart with centre total. */
export function Donut({
  segments,
  size = 132,
  thickness = 16,
}: {
  segments: DonutSegment[];
  size?: number;
  thickness?: number;
}) {
  const total = segments.reduce((s, x) => s + x.value, 0);
  const r = (size - thickness) / 2;
  const c = 2 * Math.PI * r;
  let offset = 0;

  return (
    <svg width={size} height={size} role="img" aria-label="donut" style={{ display: "block" }}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#e0e0e0" strokeWidth={thickness} />
      {total > 0 &&
        segments.map((s, i) => {
          const frac = s.value / total;
          const dash = frac * c;
          const seg = (
            <circle
              key={i}
              cx={size / 2}
              cy={size / 2}
              r={r}
              fill="none"
              stroke={s.color}
              strokeWidth={thickness}
              strokeDasharray={`${dash} ${c - dash}`}
              strokeDashoffset={-offset}
              transform={`rotate(-90 ${size / 2} ${size / 2})`}
            />
          );
          offset += dash;
          return seg;
        })}
      <text
        x="50%"
        y="50%"
        textAnchor="middle"
        dominantBaseline="central"
        style={{ fontSize: 22, fontWeight: 700, fill: "#161616" }}
      >
        {total}
      </text>
    </svg>
  );
}

/** Legend list for donut segments. */
export function ChartLegend({ segments }: { segments: DonutSegment[] }) {
  const total = segments.reduce((s, x) => s + x.value, 0) || 1;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {segments.map((s) => (
        <div key={s.label} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12 }}>
          <span className="sa-dot" style={{ background: s.color }} />
          <span style={{ color: "#525252", flex: 1 }}>{s.label}</span>
          <span style={{ color: "#161616", fontWeight: 600 }}>{s.value}</span>
          <span style={{ color: "#8d8d8d", width: 40, textAlign: "right" }}>
            {Math.round((s.value / total) * 100)}%
          </span>
        </div>
      ))}
    </div>
  );
}
