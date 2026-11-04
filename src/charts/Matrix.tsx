import * as d3 from "d3";
import { useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { colorScales, ScaleLegend, Tooltip } from "./common";

/** Row x column matrix with a diverging scale centred on 0 (e.g. forecast skill). Values print in cells when there is room. */
export function Matrix({ rows, cols, value, label, limit, format = (v: number) => d3.format("+.2f")(v).replace("-", "-"), rowNote, onRowClick, flip, groupOf }: {
  rows: string[]; cols: string[]; value: (r: string, c: string) => number | null | undefined; label: string; limit?: number;
  format?: (v: number) => string; rowNote?: (r: string) => string | undefined; onRowClick?: (r: string) => void; flip?: boolean; groupOf?: (r: string) => string;
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ r: string; c: string; x: number; y: number } | null>(null);
  const left = 112, top = 26, rowH = 26, headH = 30;
  const ys: number[] = []; const heads: { y: number; label: string }[] = [];
  let yy = top;
  rows.forEach((r, i) => {
    if (groupOf && (i === 0 || groupOf(r) !== groupOf(rows[i - 1]))) { heads.push({ y: yy, label: groupOf(r) }); yy += headH; }
    ys.push(yy); yy += rowH;
  });
  const cw = Math.max(36, Math.min(110, (width - left) / Math.max(1, cols.length)));
  const vals = rows.flatMap((r) => cols.map((c) => value(r, c))).filter((v): v is number => v != null && Number.isFinite(v));
  const L = limit ?? (d3.quantile(vals.map(Math.abs).sort(d3.ascending), 0.95) || 1);
  const { div } = colorScales();
  const col = (v: number) => div(0.5 + (flip ? -1 : 1) * Math.max(-0.5, Math.min(0.5, v / (2 * L))));
  const lum = (c: string) => { const x = d3.lab(c); return x.l; };
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={Math.min(width, left + cw * cols.length + 4)} height={yy + 4} role="img" aria-label={label}>
          {heads.map((g) => <text key={g.label} x={4} y={g.y + headH / 2 + 2} dy="0.32em" style={{ fill: "var(--ink-2)", fontSize: 11.5, fontWeight: 600, letterSpacing: ".04em", textTransform: "uppercase" }}>{g.label}</text>)}
          {cols.map((c, j) => <text key={c} x={left + j * cw + cw / 2} y={14} textAnchor="middle" style={{ fill: "var(--ink-2)", fontWeight: 600 }}>{c}</text>)}
          {rows.map((r, i) => (
            <g key={r} transform={`translate(0,${ys[i]})`} style={{ cursor: onRowClick ? "pointer" : undefined }} onClick={() => onRowClick?.(r)}>
              <text x={left - 8} y={rowH / 2} dy="0.32em" textAnchor="end" style={{ fill: "var(--ink-2)" }}>{r}{rowNote?.(r) ?? ""}</text>
              {cols.map((c, j) => {
                const v = value(r, c);
                const fill = v == null ? "var(--surface-3)" : col(v);
                return (
                  <g key={c} onPointerMove={(e) => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ r, c, x: e.clientX - b.left, y: e.clientY - b.top }); }} onPointerLeave={() => setHover(null)}>
                    <rect x={left + j * cw + 1} y={1} width={cw - 2} height={rowH - 2} rx={3} fill={fill} stroke={hover?.r === r && hover.c === c ? "var(--ink)" : "none"} />
                    {v != null && cw >= 44 && <text x={left + j * cw + cw / 2} y={rowH / 2} dy="0.32em" textAnchor="middle" style={{ fill: lum(fill) > 60 ? "#1c1c1c" : "#f4f4f4", fontSize: 11 }}>{format(v)}</text>}
                  </g>
                );
              })}
            </g>
          ))}
        </svg>
      )}
      <div style={{ marginTop: 6 }}><ScaleLegend kind="div" lo={-L} hi={L} label={label} format={format} flip={flip} /></div>
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">{hover.r}, {hover.c}</div>
          <div className="t-row"><span>{label}</span><b>{value(hover.r, hover.c) == null ? "-" : format(value(hover.r, hover.c) as number)}</b></div>
        </Tooltip>
      )}
    </div>
  );
}
