import * as d3 from "d3";
import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { fmtDay, fmtDayLong, fmtNum } from "../lib/format";
import { AxisBottom, AxisLeft, Tooltip } from "./common";

export interface LineSeries {
  id: string; label: string; color: string; values: (number | null)[];
  band?: { lo: (number | null)[]; hi: (number | null)[] }; dashed?: boolean; width?: number; points?: boolean; muted?: boolean; bandLabel?: string;
}
export interface VRule { date: Date; label: string; color?: string; span?: [Date, Date] }

/** Time series chart: lines + optional bands, crosshair tooltip, drag-to-zoom (mouse/pen), range presets, reference rules. */
export function LineChart({ x, series, height = 300, yLabel, format = (v: number) => fmtNum(v), rules = [], zero = false, yDomain, presets = true, onHoverIndex, animate = false }: {
  x: Date[]; series: LineSeries[]; height?: number; yLabel?: string; format?: (v: number) => string; rules?: VRule[]; zero?: boolean;
  yDomain?: [number, number]; presets?: boolean; onHoverIndex?: (i: number | null) => void; animate?: boolean;
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [domain, setDomain] = useState<[Date, Date] | null>(null);
  const [hover, setHover] = useState<{ i: number; px: number; py: number } | null>(null);
  const brushRef = useRef<SVGGElement>(null);
  const m = { top: 14, right: 16, bottom: 26, left: 52 };
  const iw = Math.max(10, width - m.left - m.right), ih = height - m.top - m.bottom;
  const full = useMemo(() => (x.length ? [x[0], x[x.length - 1]] as [Date, Date] : [new Date(), new Date()] as [Date, Date]), [x]);
  const dom = domain ?? full;
  const xs = useMemo(() => d3.scaleUtc().domain(dom).range([m.left, m.left + iw]), [dom, iw, m.left]);
  const inView = useMemo(() => x.map((d) => d >= dom[0] && d <= dom[1]), [x, dom]);
  const ys = useMemo(() => {
    let lo = Infinity, hi = -Infinity;
    series.forEach((s) => {
      const arrs = [s.values, s.band?.lo, s.band?.hi].filter(Boolean) as (number | null)[][];
      arrs.forEach((a) => a.forEach((v, i) => { if (v != null && inView[i]) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }));
    });
    if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
    const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.1 || 1;
    return d3.scaleLinear().domain(yDomain ?? [lo - pad, hi + pad]).range([m.top + ih, m.top]).nice();
  }, [series, inView, zero, yDomain, ih, m.top]);

  useEffect(() => {
    const g = brushRef.current;
    if (!g || iw < 20) return;
    const brush = d3.brushX().extent([[m.left, m.top], [m.left + iw, m.top + ih]]).touchable(() => false)
      .on("end", (ev: d3.D3BrushEvent<unknown>) => {
        if (!ev.selection) return;
        const [a, b] = ev.selection as [number, number];
        if (b - a > 6) setDomain([xs.invert(a), xs.invert(b)]);
        d3.select(g).call(brush.move as never, null);
      });
    const sel = d3.select(g).call(brush as never);
    sel.select(".selection").attr("fill", "var(--accent)").attr("fill-opacity", 0.12).attr("stroke", "none");
    sel.on("dblclick", () => setDomain(null));
    return () => { sel.on(".brush", null); };
  }, [xs, iw, ih, m.left, m.top]);

  const line = (vals: (number | null)[]) => d3.line<number | null>().defined((v, i) => v != null && inView[i]).x((_, i) => xs(x[i])).y((v) => ys(v as number))(vals) ?? "";
  const area = (lo: (number | null)[], hi: (number | null)[]) => d3.area<number>().defined((i) => lo[i] != null && hi[i] != null && inView[i])
    .x((i) => xs(x[i])).y0((i) => ys(lo[i] as number)).y1((i) => ys(hi[i] as number))(d3.range(x.length)) ?? "";

  const move = (ev: RPointerEvent) => {
    const rect = (ev.currentTarget as SVGGElement).ownerSVGElement!.getBoundingClientRect();
    const px = ev.clientX - rect.left;
    const t = xs.invert(px);
    const i = d3.bisector((d: Date) => d).center(x, t);
    if (i >= 0 && i < x.length && inView[i]) { setHover({ i, px: xs(x[i]), py: ev.clientY - rect.top }); onHoverIndex?.(i); }
  };
  const presetsList: { label: string; d: [Date, Date] | null }[] = [
    { label: "All", d: null },
    { label: "Mar-Jun", d: [new Date(Date.UTC(2026, 2, 1)), full[1]] },
    { label: "Apr-May", d: [new Date(Date.UTC(2026, 3, 1)), new Date(Date.UTC(2026, 4, 31))] },
  ];
  return (
    <div className="chart" ref={ref}>
      {presets && (
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", marginBottom: 4 }}>
          <div className="seg" role="group" aria-label="Date range">
            {presetsList.map((p) => {
              const on = p.d ? !!domain && +domain[0] === +p.d[0] && +domain[1] === +p.d[1] : !domain;
              return <button key={p.label} aria-pressed={on} onClick={() => setDomain(p.d)}>{p.label}</button>;
            })}
          </div>
          <span className="small muted">{domain && !presetsList.some((p) => p.d && +p.d[0] === +domain[0]) ? `${fmtDayLong(domain[0])} - ${fmtDayLong(domain[1])}, double-click to reset` : "Drag across the chart to zoom"}</span>
        </div>
      )}
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`${series.map((s) => s.label).join(", ")} over time`}>
          <defs><clipPath id={`clip-${iw}-${ih}`}><rect x={m.left} y={m.top - 2} width={iw} height={ih + 4} /></clipPath></defs>
          <AxisLeft scale={ys} x={m.left} width={iw} format={format} label={yLabel} />
          <AxisBottom scale={xs} y={m.top + ih} width={iw} format={fmtDay as never} />
          <g clipPath={`url(#clip-${iw}-${ih})`}>
            {rules.map((r, i) => r.span ? (
              <rect key={i} x={xs(r.span[0])} width={Math.max(1, xs(r.span[1]) - xs(r.span[0]))} y={m.top} height={ih} fill={r.color ?? "var(--accent)"} opacity={0.1} />
            ) : null)}
            {zero && ys.domain()[0] < 0 && <line x1={m.left} x2={m.left + iw} y1={ys(0)} y2={ys(0)} stroke="var(--ink-3)" strokeWidth={1} />}
            {series.map((s) => s.band && <path key={s.id + "b"} d={area(s.band.lo, s.band.hi)} fill={s.color} opacity={0.14} />)}
            {series.map((s) => (
              <path key={s.id} d={line(s.values)} fill="none" stroke={s.color} strokeWidth={s.width ?? 2} strokeDasharray={s.dashed ? "5 4" : undefined}
                opacity={s.muted ? 0.3 : 1} strokeLinejoin="round" strokeLinecap="round"
                {...(animate && !s.dashed && !s.muted ? { pathLength: 1, className: "draw-in", style: { ["--len" as string]: 1 } } : {})} />
            ))}
            {series.filter((s) => s.points).map((s) => s.values.map((v, i) => v != null && inView[i] ? <circle key={s.id + i} cx={xs(x[i])} cy={ys(v)} r={1.6} fill={s.color} opacity={0.55} /> : null))}
            {rules.map((r, i) => !r.span && r.date >= dom[0] && r.date <= dom[1] ? (
              <g key={"r" + i}>
                <line x1={xs(r.date)} x2={xs(r.date)} y1={m.top} y2={m.top + ih} stroke={r.color ?? "var(--ink-3)"} strokeWidth={1.2} />
                <text x={xs(r.date) + 4} y={m.top + 10 + (i % 3) * 13} style={{ fontSize: 11, fill: "var(--ink-2)" }}>{r.label}</text>
              </g>
            ) : null)}
          </g>
          {hover && (
            <g pointerEvents="none">
              <line x1={hover.px} x2={hover.px} y1={m.top} y2={m.top + ih} stroke="var(--ink-3)" strokeWidth={1} />
              {series.filter((s) => !s.muted).map((s) => s.values[hover.i] != null && (
                <circle key={s.id} cx={hover.px} cy={ys(s.values[hover.i] as number)} r={4.5} fill={s.color} stroke="var(--surface)" strokeWidth={2} />
              ))}
            </g>
          )}
          <g ref={brushRef} onPointerMove={move} onPointerDown={move} onPointerLeave={() => { setHover(null); onHoverIndex?.(null); }} />
        </svg>
      )}
      {hover && width > 0 && (
        <Tooltip x={hover.px} y={hover.py} width={width}>
          <div className="t-head">{fmtDayLong(x[hover.i])}</div>
          {series.filter((s) => !s.muted).map((s) => (
            <div className="t-row" key={s.id}>
              <span><span className={`swatch line`} style={{ ["--c" as string]: s.color }} />{s.label}</span>
              <b>{s.values[hover.i] == null ? "-" : format(s.values[hover.i] as number)}</b>
            </div>
          ))}
          {series.some((s) => s.band) && series.filter((s) => s.band).slice(0, 2).map((s) => (
            <div className="t-row small muted" key={s.id + "r"}><span>{s.label} {s.bandLabel ?? "25-75%"}</span><span>{fmtRange(s.band!.lo[hover.i], s.band!.hi[hover.i], format)}</span></div>
          ))}
        </Tooltip>
      )}
    </div>
  );
}
const fmtRange = (a: number | null, b: number | null, f: (v: number) => string) => (a == null || b == null ? "-" : `${f(a)} - ${f(b)}`);

export function Legend({ items }: { items: { label: string; color: string; dashed?: boolean; band?: boolean; box?: boolean }[] }) {
  return (
    <div className="legend" aria-label="Legend">
      {items.map((it) => (
        <span key={it.label}>
          {it.box ? <span className="swatch" style={{ ["--c" as string]: it.color }} /> : it.band ? <span className="swatch" style={{ ["--c" as string]: it.color, opacity: 0.25 }} />
            : <svg width="18" height="8" aria-hidden><line x1="1" x2="17" y1="4" y2="4" stroke={it.color} strokeWidth="2.4" strokeDasharray={it.dashed ? "4 3" : undefined} strokeLinecap="round" /></svg>}
          {it.label}
        </span>
      ))}
    </div>
  );
}
