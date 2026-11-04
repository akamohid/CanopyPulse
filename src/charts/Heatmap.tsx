import * as d3 from "d3";
import { useEffect, useRef, useState } from "react";
import { useSize, useThemeVersion } from "../lib/hooks";
import { fmtDayLong, fmtMonth } from "../lib/format";
import { colorScales, ScaleLegend, Tooltip } from "./common";

/** Dense rows x days grid drawn on a canvas (e.g. 25 bands x 153 days). Diverging scale centred on 0, or sequential. */
export function Heatmap({ rows, days, values, label, kind = "div", limit, format = (v: number) => d3.format("+.1f")(v).replace("-", "-"), rowHeight = 12 }: {
  rows: string[]; days: Date[]; values: (number | null)[][]; label: string; kind?: "div" | "seq"; limit?: number; format?: (v: number) => string; rowHeight?: number;
}) {
  const tv = useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const left = 58, top = 4, bottom = 22;
  const iw = Math.max(10, width - left - 8), ih = rows.length * rowHeight;
  const flat = values.flat().filter((v): v is number => v != null && Number.isFinite(v));
  const L = limit ?? (d3.quantile(flat.map(Math.abs).sort(d3.ascending), 0.97) || 1);
  const [lo, hi] = kind === "div" ? [-L, L] : (d3.extent(flat) as [number, number]);
  useEffect(() => {
    const cv = canvas.current; if (!cv || width <= 0) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(iw * dpr); cv.height = Math.round(ih * dpr);
    const ctx = cv.getContext("2d")!; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, iw, ih);
    const { seq, div } = colorScales();
    const cw = iw / days.length;
    values.forEach((row, r) => row.forEach((v, c) => {
      if (v == null || !Number.isFinite(v)) return;
      const t = Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1)));
      ctx.fillStyle = kind === "div" ? div(t) : seq(0.08 + 0.92 * t);
      ctx.fillRect(c * cw, r * rowHeight, Math.ceil(cw) + 0.5, rowHeight - 1);
    }));
  }, [values, width, iw, ih, days.length, lo, hi, kind, rowHeight, tv]);
  const months = d3.utcMonths(days[0], days[days.length - 1]);
  const xOf = (d: Date) => ((+d - +days[0]) / (86400000 * days.length)) * iw;
  return (
    <div className="chart" ref={ref}>
      <div style={{ position: "relative", height: ih + top + bottom }}>
        {rows.map((r, i) => (i % Math.max(1, Math.ceil(12 / rowHeight)) === 0) && (
          <span key={r} className="hm-label" style={{ top: top + i * rowHeight + rowHeight / 2, width: left - 8 }}>{r}</span>
        ))}
        <canvas ref={canvas} style={{ position: "absolute", left, top, width: iw, height: ih }} aria-label={label} role="img"
          onPointerMove={(e) => {
            const b = e.currentTarget.getBoundingClientRect();
            const c = Math.floor(((e.clientX - b.left) / iw) * days.length), r = Math.floor((e.clientY - b.top) / rowHeight);
            if (r < 0 || r >= rows.length || c < 0 || c >= days.length) { setHover(null); return; }
            setHover({ r, c, x: e.clientX - b.left + left, y: e.clientY - b.top + top });
          }} onPointerLeave={() => setHover(null)} />
        {months.map((d) => <span key={+d} className="hm-month" style={{ left: left + xOf(d), top: top + ih + 4 }}>{fmtMonth(d)}</span>)}
      </div>
      <ScaleLegend kind={kind} lo={lo} hi={hi} label={label} format={format} />
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">{rows[hover.r]}, {fmtDayLong(days[hover.c])}</div>
          <div className="t-row"><span>{label}</span><b>{values[hover.r][hover.c] == null ? "no data" : format(values[hover.r][hover.c] as number)}</b></div>
        </Tooltip>
      )}
    </div>
  );
}
