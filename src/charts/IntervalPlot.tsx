import * as d3 from "d3";
import { ReactNode, useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { Tooltip } from "./common";

export interface IntervalRow { id: string; label: string; mid: number | null; lo?: number | null; hi?: number | null; color: string; group?: string; hollow?: boolean; tip?: ReactNode }

/** One row per item: a point estimate with its interval (whisker), optional reference line and labelled groups.
 *  Works for any numeric axis; pass `format` to show dates (day of year) or signed effects. */
export function IntervalPlot({ rows, format = (v: number) => d3.format("+.2f")(v).replace("-", "-"), refValue, refLabel, label, domain, marks = [] }: {
  rows: IntervalRow[]; format?: (v: number) => string; refValue?: number; refLabel?: string; label: string; domain?: [number, number];
  marks?: { value: number; label: string; color?: string }[];
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const left = 132, right = 18, top = 30, rowH = 24, headH = 30;
  const ys: number[] = []; const heads: { y: number; label: string }[] = [];
  let yy = top;
  rows.forEach((r, i) => {
    if (r.group && (i === 0 || r.group !== rows[i - 1].group)) { heads.push({ y: yy, label: r.group }); yy += headH; }
    ys.push(yy + rowH / 2); yy += rowH;
  });
  const vals = rows.flatMap((r) => [r.lo, r.mid, r.hi]).filter((v): v is number => v != null && Number.isFinite(v));
  const ext = domain ?? (d3.extent([...vals, ...(refValue != null ? [refValue] : []), ...marks.map((m) => m.value)]) as [number, number]);
  const x = d3.scaleLinear().domain(ext[0] === ext[1] ? [ext[0] - 1, ext[1] + 1] : ext).nice().range([left, Math.max(left + 50, width - right)]);
  const h = yy + 12;
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={h} role="img" aria-label={label}>
          {x.ticks(Math.max(2, Math.floor((width - left) / 86))).map((t) => (
            <g key={t}><line x1={x(t)} x2={x(t)} y1={top - 4} y2={h - 6} stroke="var(--grid)" /><text x={x(t)} y={top - 10} textAnchor="middle">{format(t)}</text></g>
          ))}
          {refValue != null && <line x1={x(refValue)} x2={x(refValue)} y1={top - 4} y2={h - 6} stroke="var(--ink-3)" strokeWidth={1.2} />}
          {refValue != null && refLabel && <text x={x(refValue) + 4} y={h - 8} style={{ fontSize: 11 }}>{refLabel}</text>}
          {marks.map((m) => (
            <g key={m.label}>
              <line x1={x(m.value)} x2={x(m.value)} y1={top - 4} y2={h - 6} stroke={m.color ?? "var(--accent)"} strokeDasharray="4 3" strokeWidth={1.4} />
              <text x={x(m.value) + 4} y={h - 8} style={{ fontSize: 11, fill: m.color ?? "var(--accent)" }}>{m.label}</text>
            </g>
          ))}
          {heads.map((g) => (
            <g key={g.label + g.y}>
              <rect x={0} y={g.y + 4} width={width} height={headH - 8} fill="var(--surface-2)" rx={4} />
              <text x={10} y={g.y + headH / 2} dy="0.32em" style={{ fill: "var(--ink-2)", fontSize: 11.5, fontWeight: 600, letterSpacing: ".04em", textTransform: "uppercase" }}>{g.label}</text>
            </g>
          ))}
          {rows.map((r, i) => {
            const y = ys[i];
            return (
              <g key={r.id} onPointerMove={(e) => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ i, x: e.clientX - b.left, y: e.clientY - b.top }); }} onPointerLeave={() => setHover(null)}>
                <rect x={0} y={y - rowH / 2} width={width} height={rowH} fill={hover?.i === i ? "var(--surface-2)" : "transparent"} />
                <text x={left - 8} y={y} dy="0.32em" textAnchor="end" style={{ fill: "var(--ink-2)" }}>{r.label}</text>
                {r.lo != null && r.hi != null && (
                  <>
                    <line x1={x(r.lo)} x2={x(r.hi)} y1={y} y2={y} stroke={r.color} strokeWidth={2.2} strokeLinecap="round" opacity={0.75} />
                    <line x1={x(r.lo)} x2={x(r.lo)} y1={y - 4} y2={y + 4} stroke={r.color} strokeWidth={1.6} />
                    <line x1={x(r.hi)} x2={x(r.hi)} y1={y - 4} y2={y + 4} stroke={r.color} strokeWidth={1.6} />
                  </>
                )}
                {r.mid != null && <circle cx={x(r.mid)} cy={y} r={5.2} fill={r.hollow ? "var(--surface)" : r.color} stroke={r.hollow ? r.color : "var(--surface)"} strokeWidth={r.hollow ? 2 : 1.5} />}
              </g>
            );
          })}
        </svg>
      )}
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">{rows[hover.i].label}</div>
          <div className="t-row"><span>Estimate</span><b>{rows[hover.i].mid == null ? "-" : format(rows[hover.i].mid as number)}</b></div>
          {rows[hover.i].lo != null && rows[hover.i].hi != null && (
            <div className="t-row"><span>Interval</span><b>{format(rows[hover.i].lo as number)} to {format(rows[hover.i].hi as number)}</b></div>
          )}
          {rows[hover.i].tip}
        </Tooltip>
      )}
    </div>
  );
}
