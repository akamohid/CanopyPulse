import * as d3 from "d3";
import { useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { fmtInt } from "../lib/format";
import { AxisLeft, Tooltip } from "./common";

export interface BarSeries { id: string; label: string; color: string; values: number[] }

/** Vertical bars by category. mode "stack" stacks the series (2px surface gap between segments), "group" puts them side by side. */
export function BarChart({ categories, series, mode = "stack", height = 260, format = (v: number) => fmtInt(v), yLabel }: {
  categories: string[]; series: BarSeries[]; mode?: "stack" | "group"; height?: number; format?: (v: number) => string; yLabel?: string;
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ c: number; x: number; y: number } | null>(null);
  const m = { top: 14, right: 10, bottom: 28, left: 52 };
  const iw = Math.max(10, width - m.left - m.right), ih = height - m.top - m.bottom;
  const x0 = d3.scaleBand().domain(categories).range([m.left, m.left + iw]).paddingInner(0.28).paddingOuter(0.12);
  const totals = categories.map((_, i) => (mode === "stack" ? d3.sum(series, (s) => s.values[i]) : d3.max(series, (s) => s.values[i]) ?? 0));
  const minV = mode === "group" ? Math.min(0, d3.min(series, (s) => d3.min(s.values)) ?? 0) : 0;
  const y = d3.scaleLinear().domain([minV * 1.05, Math.max(0, d3.max(totals) ?? 1) * 1.05 || 1]).range([m.top + ih, m.top]).nice();
  const x1 = d3.scaleBand().domain(series.map((s) => s.id)).range([0, x0.bandwidth()]).padding(0.12);
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`Bar chart of ${series.map((s) => s.label).join(", ")}`}>
          <AxisLeft scale={y} x={m.left} width={iw} format={(d3.max(totals) ?? 0) < 10 || minV < 0 ? format : (v) => d3.format("~s")(v)} label={yLabel} />
          {categories.map((c, i) => {
            let acc = 0;
            return (
              <g key={c} onPointerMove={(e) => { const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ c: i, x: e.clientX - r.left, y: e.clientY - r.top }); }} onPointerLeave={() => setHover(null)}>
                <rect x={x0(c)! - 4} y={m.top} width={x0.bandwidth() + 8} height={ih} fill={hover?.c === i ? "var(--surface-2)" : "transparent"} />
                {series.map((s) => {
                  const v = s.values[i] || 0;
                  if (mode === "stack") {
                    const y0 = y(acc), y1 = y(acc + v); acc += v;
                    const h = Math.max(0, y0 - y1 - (v > 0 ? 2 : 0));
                    return v > 0 ? <rect key={s.id} x={x0(c)} y={y1} width={x0.bandwidth()} height={h} rx={2} fill={s.color} /> : null;
                  }
                  return <rect key={s.id} x={x0(c)! + x1(s.id)!} y={Math.min(y(v), y(0))} width={x1.bandwidth()} height={Math.abs(y(0) - y(v))} rx={2} fill={s.color} />;
                })}
                <text x={x0(c)! + x0.bandwidth() / 2} y={m.top + ih + 17} textAnchor="middle">{c}</text>
              </g>
            );
          })}
          <line x1={m.left} x2={m.left + iw} y1={y(0)} y2={y(0)} stroke="var(--axis)" />
        </svg>
      )}
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">{categories[hover.c]}</div>
          {series.map((s) => <div className="t-row" key={s.id}><span><span className="swatch" style={{ ["--c" as string]: s.color }} />{s.label}</span><b>{format(s.values[hover.c] || 0)}</b></div>)}
          {mode === "stack" && <div className="t-row"><span>Total</span><b>{format(d3.sum(series, (s) => s.values[hover.c] || 0))}</b></div>}
        </Tooltip>
      )}
    </div>
  );
}
