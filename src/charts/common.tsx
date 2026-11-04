import * as d3 from "d3";
import { ReactNode } from "react";
import { cssVar } from "../lib/hooks";

export interface Margin { top: number; right: number; bottom: number; left: number }

/** Reads the theme's colour tokens at render time (call inside render; re-render on theme change via useThemeVersion). */
export function colorScales() {
  const seq = d3.interpolateLab(cssVar("--seq-0") || "#e6f0fc", cssVar("--seq-1") || "#0e3d7e");
  const neg = cssVar("--div-neg") || "#2370cd", mid = cssVar("--div-mid") || "#efefef", pos = cssVar("--div-pos") || "#d4473f";
  const div = (t: number) => (t < 0.5 ? d3.interpolateLab(neg, mid)(t * 2) : d3.interpolateLab(mid, pos)((t - 0.5) * 2));
  return { seq, div, neg, mid, pos };
}

export function Tooltip({ x, y, width, children }: { x: number; y: number; width: number; children: ReactNode }) {
  const left = x > width - 230 ? Math.max(0, x - 238) : x + 14;
  return <div className="tooltip" style={{ left, top: Math.max(0, y - 10) }} role="status">{children}</div>;
}

export function AxisBottom({ scale, y, ticks, format, width }: { scale: d3.ScaleTime<number, number> | d3.ScaleLinear<number, number>; y: number; ticks?: number; format?: (d: never) => string; width: number }) {
  const tk = (scale as d3.ScaleLinear<number, number>).ticks(ticks ?? Math.max(2, Math.floor(width / 90)));
  const f = (format ?? (scale as d3.ScaleLinear<number, number>).tickFormat()) as (d: unknown) => string;
  return (
    <g className="axis" transform={`translate(0,${y})`}>
      <line x1={scale.range()[0]} x2={scale.range()[1]} stroke="var(--axis)" />
      {tk.map((t, i) => (
        <g key={i} transform={`translate(${scale(t as never)},0)`}>
          <line y2={4} stroke="var(--axis)" />
          <text y={16} textAnchor="middle">{f(t)}</text>
        </g>
      ))}
    </g>
  );
}

export function AxisLeft({ scale, x, width, ticks = 5, format, label }: { scale: d3.ScaleLinear<number, number>; x: number; width: number; ticks?: number; format?: (v: number) => string; label?: string }) {
  const tk = scale.ticks(ticks);
  const f = format ?? scale.tickFormat(ticks);
  return (
    <g className="axis">
      {tk.map((t, i) => (
        <g key={i} transform={`translate(0,${scale(t)})`}>
          <line x1={x} x2={x + width} stroke="var(--grid)" />
          <text x={x - 6} dy="0.32em" textAnchor="end">{String(f(t)).replace("-", "-")}</text>
        </g>
      ))}
      {label && <text x={x} y={scale.range()[1] - 8} textAnchor="start" style={{ fontSize: 11.5 }}>{label}</text>}
    </g>
  );
}

export function ScaleLegend({ kind, lo, hi, label, format = (v: number) => d3.format(".3~g")(v), flip }: { kind: "seq" | "div"; lo: number; hi: number; label?: string; format?: (v: number) => string; flip?: boolean }) {
  const c = colorScales();
  const base = kind === "seq" ? c.seq : c.div;
  const fn = flip ? (t: number) => base(1 - t) : base;
  const stops = d3.range(0, 1.001, 0.1).map((t) => `${fn(t)} ${t * 100}%`).join(",");
  return (
    <div className="scale-legend">
      {label && <span>{label}</span>}
      <span>{format(lo)}</span>
      <span className="bar" style={{ background: `linear-gradient(90deg, ${stops})` }} />
      <span>{format(hi)}</span>
    </div>
  );
}
