import * as d3 from "d3";
import { useState } from "react";
import { dataUrl, Tile } from "../lib/data";
import { useSize, useThemeVersion } from "../lib/hooks";
import { colorScales, ScaleLegend, Tooltip } from "./common";
import { PaletteLegend } from "./IndexImage";

/** Canopy tiles drawn at their real image position over a real camera frame.
 *  kind "seq" = magnitude (one-hue ramp), "div" = signed values around a midpoint, "cat" = discrete classes (zones). */
export function TileMap({ tiles, values, background, kind = "seq", domain, selected, onSelect, label, format = (v: number) => d3.format(".3~g")(v), showBad = true, catColors, palette }: {
  tiles: Tile[]; values: Map<number, number | null>; background?: string; kind?: "seq" | "div" | "cat"; domain?: [number, number];
  selected?: number | null; onSelect?: (id: number | null) => void; label: string; format?: (v: number) => string; showBad?: boolean;
  catColors?: string[];
  /** optional colour ramp for "seq" maps (e.g. the index family's colours); the theme ramp otherwise */
  palette?: (t: number) => string;
}) {
  useThemeVersion();
  const [ref, width] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ t: Tile; x: number; y: number } | null>(null);
  const W = 409, H = 217, S = 24, k = width / W;
  const vals = Array.from(values.values()).filter((v): v is number => v != null && Number.isFinite(v));
  let [lo, hi] = domain ?? [d3.quantile(vals.sort(d3.ascending), 0.02) ?? 0, d3.quantile(vals, 0.98) ?? 1];
  if (kind === "div" && !domain) { const a = Math.max(Math.abs(lo), Math.abs(hi)) || 1; lo = -a; hi = a; }
  const { seq, div } = colorScales();
  const color = (v: number) => {
    if (kind === "cat") return catColors?.[v] ?? "var(--ink-3)";
    const t = Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1)));
    return kind === "seq" ? (palette ? palette(0.08 + 0.92 * t) : seq(0.08 + 0.92 * t)) : div(t);
  };
  return (
    <div className="chart tilemap" ref={ref}>
      {width > 0 && (
        <svg width={width} height={H * k} role="img" aria-label={label} onPointerLeave={() => setHover(null)}>
          {background && <image href={dataUrl(background)} x={0} y={0} width={W * k} height={H * k} preserveAspectRatio="none" style={{ opacity: "var(--scene-opacity)" }} />}
          {!background && <rect width={W * k} height={H * k} fill="var(--surface-3)" />}
          {tiles.map((t) => {
            const v = values.get(t.id);
            const has = v != null && Number.isFinite(v);
            if (!t.good && !showBad) return null;
            const sel = selected === t.id;
            return (
              <rect key={t.id} x={(t.cx - S / 2) * k + 1} y={(t.cy - S / 2) * k + 1} width={S * k - 2} height={S * k - 2} rx={2}
                fill={has ? color(v as number) : "transparent"} fillOpacity={has ? 0.88 : 0}
                stroke={sel ? "var(--ink)" : !t.good ? "var(--bad)" : has ? "none" : "var(--line-strong)"} strokeWidth={sel ? 2.5 : 1}
                strokeDasharray={!t.good ? "3 2" : undefined} style={{ cursor: onSelect ? "pointer" : "default" }}
                onPointerMove={(e) => { const b = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect(); setHover({ t, x: e.clientX - b.left, y: e.clientY - b.top }); }}
                onClick={() => onSelect?.(sel ? null : t.id)} />
            );
          })}
        </svg>
      )}
      {kind !== "cat" && <div style={{ marginTop: 8 }}>{kind === "seq" && palette ? <PaletteLegend fn={(t) => palette(0.08 + 0.92 * t)} lo={lo} hi={hi} label={label} format={format} /> : <ScaleLegend kind={kind} lo={lo} hi={hi} label={label} format={format} />}</div>}
      {background && <div className="small muted" style={{ marginTop: 4 }}>Background: one raw frame from the dataset, for orientation only.</div>}
      {hover && (
        <Tooltip x={hover.x} y={hover.y} width={width}>
          <div className="t-head">Tile {hover.t.id} <span className="muted">(x {hover.t.cx}, y {hover.t.cy})</span></div>
          <div className="t-row"><span>{label}</span><b>{values.get(hover.t.id) == null ? "-" : format(values.get(hover.t.id) as number)}</b></div>
          {!hover.t.good && <div className="small" style={{ color: "var(--bad)" }}>Dropped by tile QC: {hover.t.reason}</div>}
          {onSelect && <div className="small muted">Click to {selected === hover.t.id ? "clear" : "select"}</div>}
        </Tooltip>
      )}
    </div>
  );
}
