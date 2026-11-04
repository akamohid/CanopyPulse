import * as d3 from "d3";
import { useState, type ReactNode } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { fmtDayLong } from "../lib/format";
import { colorScales, ScaleLegend, Tooltip } from "./common";

/** One row of weekly columns per series (e.g. per camera); cell colour = value on a one-hue sequential scale.
 *  Days with no data are drawn as an outlined empty cell. */
export function CalendarHeatmap({ rows, start, end, label, format = (v: number) => String(v), extra }: {
  rows: { id: string; label: string; values: Map<string, number> }[]; start: Date; end: Date; label: string; format?: (v: number) => string;
  extra?: (rowId: string, day: string) => ReactNode;
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ r: string; d: string; x: number; y: number } | null>(null);
  const days = d3.utcDays(start, d3.utcDay.offset(end, 1));
  const weeks = d3.utcMonday.count(d3.utcMonday.floor(start), end) + 1;
  const left = 64, gap = 2;
  const cell = Math.max(6, Math.min(22, Math.floor((width - left) / weeks) - gap));
  const rowH = 7 * (cell + gap);
  const all = rows.flatMap((r) => Array.from(r.values.values()));
  const lo = d3.min(all) ?? 0, hi = d3.max(all) ?? 1;
  const { seq } = colorScales();
  const col = (v: number) => seq(0.1 + 0.9 * (hi > lo ? (v - lo) / (hi - lo) : 1));
  const fmt = d3.utcFormat("%Y-%m-%d");
  const monthStarts = d3.utcMonths(start, end);
  const height = rows.length * (rowH + 22) + 18;
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={label}>
          {monthStarts.map((ms) => {
            const w = d3.utcMonday.count(d3.utcMonday.floor(start), ms);
            return <text key={+ms} x={left + w * (cell + gap)} y={11}>{d3.utcFormat("%b")(ms)}</text>;
          })}
          {rows.map((r, ri) => {
            const y0 = 18 + ri * (rowH + 22);
            return (
              <g key={r.id} transform={`translate(0,${y0})`}>
                <text x={0} y={rowH / 2} dy="0.32em" style={{ fill: "var(--ink-2)", fontWeight: 600 }}>{r.label}</text>
                {days.map((d) => {
                  const k = fmt(d), v = r.values.get(k);
                  const w = d3.utcMonday.count(d3.utcMonday.floor(start), d), dow = (d.getUTCDay() + 6) % 7;
                  const on = hover && hover.r === r.id && hover.d === k;
                  return (
                    <rect key={k} x={left + w * (cell + gap)} y={dow * (cell + gap)} width={cell} height={cell} rx={2}
                      fill={v == null ? "transparent" : col(v)} stroke={v == null ? "var(--line-strong)" : on ? "var(--ink)" : "none"} strokeWidth={on ? 1.5 : 1}
                      onPointerEnter={(e) => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ r: r.id, d: k, x: e.clientX - b.left, y: e.clientY - b.top }); }}
                      onPointerLeave={() => setHover(null)} />
                  );
                })}
              </g>
            );
          })}
        </svg>
      )}
      <ScaleLegend kind="seq" lo={lo} hi={hi} label={label} format={(v) => format(v)} />
      {hover && (() => {
        const r = rows.find((x) => x.id === hover.r)!; const v = r.values.get(hover.d);
        return (
          <Tooltip x={hover.x} y={hover.y} width={width}>
            <div className="t-head">{r.label}, {fmtDayLong(new Date(hover.d + "T00:00:00Z"))}</div>
            <div className="t-row"><span>{label}</span><b>{v == null ? "no data" : format(v)}</b></div>
            {extra?.(hover.r, hover.d)}
          </Tooltip>
        );
      })()}
    </div>
  );
}
