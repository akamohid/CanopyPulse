import * as d3 from "d3";
import { useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { Tooltip } from "./common";

/** One row per item, one marker per measure, joined by a thin rule; a reference line at `ref` (e.g. 0 = persistence). */
export function DotPlot({ rows, measures, format = (v: number) => d3.format("+.2f")(v).replace("-", "-"), refValue = 0, refLabel, label, groupOf, domain }: {
  rows: { id: string; label: string; values: Record<string, number | null> }[]; measures: { key: string; label: string; color: string; shape?: "circle" | "square" }[];
  format?: (v: number) => string; refValue?: number; refLabel?: string; label: string; groupOf?: (id: string) => string; domain?: [number, number];
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const left = 118, right = 16, top = 30, rowH = 24, headH = 30;
  // vertical position of each row; a labelled gap opens wherever the group changes
  const ys: number[] = []; const heads: { y: number; label: string }[] = [];
  let yy = top;
  rows.forEach((r, i) => {
    if (groupOf && (i === 0 || groupOf(r.id) !== groupOf(rows[i - 1].id))) { heads.push({ y: yy, label: groupOf(r.id) }); yy += headH; }
    ys.push(yy + rowH / 2); yy += rowH;
  });
  const vals = rows.flatMap((r) => measures.map((m) => r.values[m.key])).filter((v): v is number => v != null);
  const ext = domain ?? (d3.extent([...vals, refValue]) as [number, number]);
  const clamp = (v: number) => Math.max(ext[0], Math.min(ext[1], v));
  const x = d3.scaleLinear().domain(ext).nice().range([left, Math.max(left + 50, width - right)]);
  const h = yy + 10;
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={h} role="img" aria-label={label}>
          {x.ticks(Math.max(2, Math.floor((width - left) / 80))).map((t) => (
            <g key={t}><line x1={x(t)} x2={x(t)} y1={top - 4} y2={h - 6} stroke="var(--grid)" /><text x={x(t)} y={top - 10} textAnchor="middle">{format(t)}</text></g>
          ))}
          <line x1={x(refValue)} x2={x(refValue)} y1={top - 4} y2={h - 6} stroke="var(--ink-3)" strokeWidth={1.2} />
          {refLabel && <text x={x(refValue) + 4} y={h - 8} style={{ fontSize: 11 }}>{refLabel}</text>}
          {heads.map((g) => (
            <g key={g.label}>
              <rect x={0} y={g.y + 4} width={width} height={headH - 8} fill="var(--surface-2)" rx={4} />
              <text x={10} y={g.y + headH / 2} dy="0.32em" style={{ fill: "var(--ink-2)", fontSize: 11.5, fontWeight: 600, letterSpacing: ".04em", textTransform: "uppercase" }}>{g.label}</text>
            </g>
          ))}
          {rows.map((r, i) => {
            const y = ys[i];
            const vs = measures.map((m) => r.values[m.key]).filter((v): v is number => v != null).map(clamp);
            return (
              <g key={r.id} onPointerMove={(e) => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ i, x: e.clientX - b.left, y: e.clientY - b.top }); }} onPointerLeave={() => setHover(null)}>
                <rect x={0} y={y - rowH / 2} width={width} height={rowH} fill={hover?.i === i ? "var(--surface-2)" : "transparent"} />
                <text x={left - 8} y={y} dy="0.32em" textAnchor="end" style={{ fill: "var(--ink-2)" }}>{r.label}</text>
                {vs.length > 1 && <line x1={x(d3.min(vs)!)} x2={x(d3.max(vs)!)} y1={y} y2={y} stroke="var(--line-strong)" strokeWidth={2} />}
                {measures.map((m) => {
                  const raw = r.values[m.key]; if (raw == null) return null;
                  const v = clamp(raw);
                  if (v !== raw) {
                    const dir = raw > v ? 1 : -1, cx = x(v);
                    return <path key={m.key} d={`M${cx + 6 * dir},${y} L${cx - 3 * dir},${y - 6} L${cx - 3 * dir},${y + 6} Z`} fill={m.color} stroke="var(--surface)" strokeWidth={1} />;
                  }
                  return m.shape === "square"
                    ? <rect key={m.key} x={x(v) - 4.5} y={y - 4.5} width={9} height={9} rx={1.5} fill={m.color} stroke="var(--surface)" strokeWidth={1.5} />
                    : <circle key={m.key} cx={x(v)} cy={y} r={5} fill={m.color} stroke="var(--surface)" strokeWidth={1.5} />;
                })}
              </g>
            );
          })}
        </svg>
      )}
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">{rows[hover.i].label}</div>
          {measures.map((m) => <div className="t-row" key={m.key}><span><span className="swatch" style={{ ["--c" as string]: m.color, borderRadius: m.shape === "square" ? 2 : 5 }} />{m.label}</span><b>{rows[hover.i].values[m.key] == null ? "-" : format(rows[hover.i].values[m.key] as number)}</b></div>)}
        </Tooltip>
      )}
    </div>
  );
}
