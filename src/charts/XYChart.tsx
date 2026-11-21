import * as d3 from "d3";
import { useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { fmtNum } from "../lib/format";
import { AxisBottom, AxisLeft, Tooltip } from "./common";

export interface XYSeries { id: string; label: string; color: string; values: (number | null)[]; dashed?: boolean; points?: boolean; muted?: boolean }

/** Line chart over a numeric x (wavelength, solar elevation...). Shared x for all series; crosshair snaps to the nearest x. */
export function XYChart({ x, series, height = 280, xLabel, yLabel, format = (v: number) => fmtNum(v), xFormat = (v: number) => String(v), zero, xMarks = [] }: {
  x: number[]; series: XYSeries[]; height?: number; xLabel?: string; yLabel?: string; format?: (v: number) => string; xFormat?: (v: number) => string;
  zero?: boolean; xMarks?: { x: number; label: string }[];
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ i: number; px: number; py: number } | null>(null);
  const m = { top: 14, right: 16, bottom: xLabel ? 40 : 26, left: 52 };
  const iw = Math.max(10, width - m.left - m.right), ih = height - m.top - m.bottom;
  const xs = d3.scaleLinear().domain(d3.extent(x) as [number, number]).range([m.left, m.left + iw]);
  const all = series.flatMap((s) => s.values).filter((v): v is number => v != null && Number.isFinite(v));
  let [lo, hi] = d3.extent(zero ? [...all, 0] : all) as [number, number];
  if (lo == null) { lo = 0; hi = 1; }
  const pad = (hi - lo) * 0.06 || 1;
  const ys = d3.scaleLinear().domain([lo - pad, hi + pad]).range([m.top + ih, m.top]).nice();
  const line = (vals: (number | null)[]) => d3.line<number | null>().defined((v) => v != null && Number.isFinite(v)).x((_, i) => xs(x[i])).y((v) => ys(v as number))(vals) ?? "";
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`${yLabel ?? "value"} by ${xLabel ?? "x"}`}
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect(); const px = e.clientX - r.left;
            if (px < m.left - 6 || px > m.left + iw + 6) { setHover(null); return; }
            const xv = xs.invert(px); const i = d3.leastIndex(x, (a, b) => Math.abs(a - xv) - Math.abs(b - xv)) ?? 0;
            setHover({ i, px: xs(x[i]), py: e.clientY - r.top });
          }} onPointerLeave={() => setHover(null)}>
          <AxisLeft scale={ys} x={m.left} width={iw} label={yLabel} format={format} />
          <AxisBottom scale={xs} y={m.top + ih} width={iw} format={xFormat as (d: never) => string} />
          {xLabel && <text x={m.left + iw / 2} y={height - 4} textAnchor="middle" className="axis-label">{xLabel}</text>}
          {zero && ys.domain()[0] < 0 && ys.domain()[1] > 0 && <line x1={m.left} x2={m.left + iw} y1={ys(0)} y2={ys(0)} stroke="var(--ink-3)" strokeWidth={1} />}
          {xMarks.map((mk) => (
            <g key={mk.label}><line x1={xs(mk.x)} x2={xs(mk.x)} y1={m.top} y2={m.top + ih} stroke="var(--ink-3)" strokeDasharray="3 3" /><text x={xs(mk.x) + 4} y={m.top + 10} style={{ fontSize: 11 }}>{mk.label}</text></g>
          ))}
          {series.map((s) => (
            <g key={s.id}>
              <path d={line(s.values)} fill="none" stroke={s.color} strokeWidth={s.muted ? 1 : 2} strokeOpacity={s.muted ? 0.35 : 1} strokeDasharray={s.dashed ? "5 4" : undefined} strokeLinejoin="round" strokeLinecap="round" />
              {s.points && s.values.map((v, i) => v == null ? null : <circle key={i} cx={xs(x[i])} cy={ys(v)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={1.5} />)}
            </g>
          ))}
          {hover && (
            <g pointerEvents="none">
              <line x1={hover.px} x2={hover.px} y1={m.top} y2={m.top + ih} stroke="var(--ink-3)" strokeWidth={1} />
              {series.filter((s) => !s.muted).map((s) => s.values[hover.i] == null ? null : <circle key={s.id} cx={hover.px} cy={ys(s.values[hover.i] as number)} r={4.5} fill={s.color} stroke="var(--surface)" strokeWidth={2} />)}
            </g>
          )}
        </svg>
      )}
      {hover && (
        <Tooltip x={hover.px} y={hover.py} width={width}>
          <div className="t-head">{xLabel ? `${xLabel.replace(/\s*\(.*\)/, "")}: ` : ""}{xFormat(x[hover.i])}</div>
          {series.filter((s) => !s.muted).map((s) => <div className="t-row" key={s.id}><span><span className="swatch" style={{ ["--c" as string]: s.color }} />{s.label}</span><b>{s.values[hover.i] == null ? "-" : format(s.values[hover.i] as number)}</b></div>)}
        </Tooltip>
      )}
    </div>
  );
}
