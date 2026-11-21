import * as d3 from "d3";
import { useEffect, useMemo, useRef } from "react";
import { Cube, paintIndex } from "../lib/indexmath";

/** One frame drawn as index colours. Grey pixels are saturated, almost black or not computable. */
export function IndexCanvas({ cube, values, domain, palette, mask, label, onPixel, onPick, pins, pinColors, className }: {
  cube: Cube; values: Float32Array; domain: [number, number]; palette: (t: number) => string; mask?: Uint8Array; label: string;
  onPixel?: (p: { x: number; y: number; v: number } | null) => void; onPick?: (p: { x: number; y: number }) => void;
  pins?: { x: number; y: number }[]; pinColors?: string[]; className?: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current; if (!cv) return;
    cv.width = cube.width; cv.height = cube.height;
    const ctx = cv.getContext("2d")!; const img = ctx.createImageData(cube.width, cube.height);
    paintIndex(img, values, domain, palette, mask);
    ctx.putImageData(img, 0, 0);
    pins?.forEach((pt, i) => {
      ctx.strokeStyle = (pinColors && getComputedStyle(cv).getPropertyValue(pinColors[i].slice(4, -1))) || "#fff";
      ctx.lineWidth = 1.5; ctx.strokeRect(pt.x - 2.5, pt.y - 2.5, 5, 5);
    });
  }, [cube, values, domain, palette, mask, pins, pinColors]);
  const at = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return { x: Math.min(cube.width - 1, Math.floor(((e.clientX - r.left) / r.width) * cube.width)), y: Math.min(cube.height - 1, Math.floor(((e.clientY - r.top) / r.height) * cube.height)) };
  };
  return (
    <canvas ref={ref} className={className} role="img" aria-label={label}
      onMouseMove={onPixel ? (e) => { const p = at(e); onPixel({ ...p, v: values[p.y * cube.width + p.x] }); } : undefined}
      onMouseLeave={onPixel ? () => onPixel(null) : undefined}
      onClick={onPick ? (e) => onPick(at(e)) : undefined}
      style={{ cursor: onPick ? "crosshair" : onPixel ? "crosshair" : "default" }} />
  );
}

/** Colour bar for a palette, with the low and high values at its ends. */
export function PaletteLegend({ fn, lo, hi, label, format = (v: number) => d3.format(".3~g")(v), compact }: {
  fn: (t: number) => string; lo: number; hi: number; label?: string; format?: (v: number) => string; compact?: boolean;
}) {
  const stops = useMemo(() => d3.range(0, 1.001, 0.1).map((t) => `${fn(0.04 + 0.96 * t)} ${t * 100}%`).join(","), [fn]);
  return (
    <div className={`scale-legend ${compact ? "compact" : ""}`}>
      {label && <span>{label}</span>}
      <span>{format(lo)}</span>
      <span className="bar" style={{ background: `linear-gradient(90deg, ${stops})` }} />
      <span>{format(hi)}</span>
    </div>
  );
}
