import * as d3 from "d3";
import { useEffect, useMemo, useRef, useState } from "react";
import { CamLabel, Frame, PageHead, SectionTitle, Select, Seg } from "../components/ui";
import { Heatmap } from "../charts/Heatmap";
import { Legend, LineChart } from "../charts/LineChart";
import { XYChart } from "../charts/XYChart";
import { camColor, fetchBinary } from "../lib/data";
import { colorScales } from "../charts/common";
import { useThemeVersion } from "../lib/hooks";
import { fmtMonth } from "../lib/format";
import { dateOf, Gate, useAll } from "./shared";

interface SampleFrame { file: string; bin: string; camera: string; source_type: string; time: string; bands: number; height: number; width: number; scale: string; max: number }
interface Spectra { wavelengths: number[]; days: string[]; cameras: Record<string, { waterfall_pct: (number | null)[][]; monthly_shape: Record<string, (number | null)[]>; brightness: (number | null)[] }> }

const PIN_COLORS = ["var(--cat-1)", "var(--cat-2)", "var(--cat-4)"];

export function SpectraPage() {
  const { data, error } = useAll<{ frames: SampleFrame[]; spec: Spectra }>({ frames: "sample_frames.json", spec: "spectra.json" });
  const [cam, setCam] = useState("245");
  useThemeVersion();
  return (
    <>
      <PageHead title="Spectral explorer" lede="Look inside individual 25-band frames, then at how the canopy's spectral shape changed through the season." />
      <Gate error={error} ready={!!data} what="spectra">{() => {
        const { frames, spec } = data!;
        const c = spec.cameras[cam];
        const months = Object.keys(c.monthly_shape).sort();
        const x = spec.days.map(dateOf);
        const { seq } = colorScales();
        const monthColor = (t: number) => seq(t);
        return (
          <>
            <SectionTitle title="Inside a frame" sub="Raw sensor counts of single example frames from the dataset" />
            <CubeViewer frames={frames} wl={spec.wavelengths} />

            <SectionTitle title="Seasonal change in spectral shape" sub="Full dataset, canopy tiles only, 10:00-14:00 UTC" />
            <div className="frame-toolbar standalone"><Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} /></div>
            <Frame title="Change in spectral shape by band and day" subtitle="% change vs 15 Mar-15 Apr; shape = band / mean of all 25 bands, 7-day median"
              prov="result" source="spectra_daily.csv"
              table={{ rows: spec.days.map((d, j) => ({ day: d, ...Object.fromEntries(spec.wavelengths.map((w, i) => [`${w}nm`, c.waterfall_pct[i][j]])) })), file: `spectral_shape_change_${cam}.csv` }}>
              <Heatmap rows={spec.wavelengths.map((w) => `${w} nm`)} days={x} values={c.waterfall_pct} label="Change in shape (%)" rowHeight={13} />
              <p className="small muted" style={{ marginTop: 6 }}>Brown means the band got relatively darker, green relatively brighter. Dividing by the mean of all bands removes overall brightness and auto-exposure, so only the shape is compared.</p>
            </Frame>
            <div className="grid g2" style={{ marginTop: 18 }}>
              <Frame title="Monthly mean spectral shape" subtitle={`Camera ${cam}; band / mean of 25 bands`} prov="result" source="spectra_daily.csv"
                table={{ rows: spec.wavelengths.map((w, i) => ({ wavelength_nm: w, ...Object.fromEntries(months.map((m) => [m, c.monthly_shape[m][i]])) })), file: `monthly_shape_${cam}.csv` }}>
                <XYChart x={spec.wavelengths} xLabel="Wavelength (nm)" height={260} format={(v) => v.toFixed(2)}
                  series={months.map((m, i) => ({ id: m, label: fmtMonth(dateOf(m + "-01")), color: monthColor(0.25 + (0.75 * i) / Math.max(1, months.length - 1)), values: c.monthly_shape[m] }))} />
                <Legend items={months.map((m, i) => ({ label: fmtMonth(dateOf(m + "-01")), color: monthColor(0.25 + (0.75 * i) / Math.max(1, months.length - 1)) }))} />
              </Frame>
              <Frame title="Scene brightness, 10:00-14:00 UTC" subtitle="Mean raw count of canopy tiles; follows the auto-exposure and the weather, not only the canopy" prov="result" source="spectra_daily.csv"
                table={{ rows: spec.days.map((d, i) => ({ day: d, cam245: spec.cameras["245"].brightness[i], cam246: spec.cameras["246"].brightness[i] })), file: "brightness.csv" }}>
                <LineChart x={x} height={240} presets={false} format={(v) => d3.format(",.0f")(v)}
                  series={["245", "246"].map((k) => ({ id: k, label: `Camera ${k}`, color: camColor(k), values: spec.cameras[k].brightness }))} />
                <Legend items={["245", "246"].map((k) => ({ label: `Camera ${k}`, color: camColor(k) }))} />
              </Frame>
            </div>
          </>
        );
      }}</Gate>
    </>
  );
}

function CubeViewer({ frames, wl }: { frames: SampleFrame[]; wl: number[] }) {
  const [fi, setFi] = useState(0);
  const [band, setBand] = useState(10);
  const [mode, setMode] = useState<"band" | "false">("band");
  const [pins, setPins] = useState<{ x: number; y: number }[]>([]);
  const [cube, setCube] = useState<Uint16Array | null>(null);
  const [err, setErr] = useState<string>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const f = frames[fi];
  useEffect(() => {
    let live = true; setCube(null); setErr(undefined); setPins([]);
    fetchBinary(f.bin).then((b) => live && setCube(new Uint16Array(b))).catch((e) => live && setErr(String(e)));
    return () => { live = false; };
  }, [f.bin]);
  const plane = f.width * f.height;
  const stretch = useMemo(() => {
    if (!cube) return null;
    return d3.range(f.bands).map((b) => {
      const s = Array.from(cube.subarray(b * plane, (b + 1) * plane)).sort((p, q) => p - q);
      return [s[Math.floor(s.length * 0.02)], s[Math.floor(s.length * 0.98)]] as [number, number];
    });
  }, [cube, f.bands, plane]);
  useEffect(() => {
    const cv = canvas.current; if (!cv || !cube || !stretch) return;
    cv.width = f.width; cv.height = f.height;
    const ctx = cv.getContext("2d")!; const img = ctx.createImageData(f.width, f.height);
    const ch = mode === "band" ? [band, band, band] : [wl.indexOf(794), wl.indexOf(717), wl.indexOf(665)].map((i) => (i < 0 ? 0 : i));
    for (let p = 0; p < plane; p++) {
      for (let k = 0; k < 3; k++) {
        const b = ch[k], [lo, hi] = stretch[b];
        img.data[p * 4 + k] = Math.max(0, Math.min(255, ((cube[b * plane + p] - lo) / (hi - lo || 1)) * 255));
      }
      img.data[p * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    pins.forEach((pt, i) => { ctx.strokeStyle = getComputedStyle(cv).getPropertyValue(PIN_COLORS[i].slice(4, -1)) || "#fff"; ctx.lineWidth = 1.5; ctx.strokeRect(pt.x - 2.5, pt.y - 2.5, 5, 5); });
  }, [cube, stretch, band, mode, pins, f.width, f.height, plane, wl]);
  const spectrum = (pt: { x: number; y: number }) => d3.range(f.bands).map((b) => {
    let s = 0, n = 0;
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const xx = pt.x + dx, yy = pt.y + dy;
      if (xx >= 0 && yy >= 0 && xx < f.width && yy < f.height) { s += cube![b * plane + yy * f.width + xx]; n++; }
    }
    return s / n;
  });
  return (
    <Frame title="Frame viewer" subtitle={`${f.file}, camera ${f.camera}, ${f.time} UTC, ${f.source_type === "mosaic8" ? "8-bit source, scaled x4" : "10-bit source"}`} prov="sample"
      source="raw frame from the dataset; demosaicked with the pipeline's 5 x 5 layout, 2 x 2 averaged"
      toolbar={<>
        <Select label="Frame" value={String(fi)} onChange={(v) => setFi(+v)} options={frames.map((fr, i) => ({ value: String(i), label: `Cam ${fr.camera}, ${fr.time}` }))} />
        <Seg label="Display" value={mode} onChange={setMode} options={[{ value: "band", label: "Single band" }, { value: "false", label: "False colour" }]} />
      </>}>
      {err ? <div className="chart-empty">Could not load frame: {err}</div> : (
        <div className="cube">
          <div>
            <canvas ref={canvas} aria-label="Frame image; click to sample a spectrum" onClick={(e) => {
              if (!cube) return;
              const r = e.currentTarget.getBoundingClientRect();
              const pt = { x: Math.floor(((e.clientX - r.left) / r.width) * f.width), y: Math.floor(((e.clientY - r.top) / r.height) * f.height) };
              setPins((p) => [...p, pt].slice(-3));
            }} />
            {mode === "band" ? (
              <label className="range"><span>Band B{String(band).padStart(2, "0")}, <b>{wl[band]} nm</b></span>
                <input type="range" min={0} max={f.bands - 1} value={band} onChange={(e) => setBand(+e.target.value)} aria-label="Band" /></label>
            ) : <p className="small muted" style={{ marginTop: 8 }}>Red = 794 nm (near-infrared), green = 717 nm (red edge), blue = 665 nm (red). Vegetation appears red.</p>}
            <p className="small muted">Contrast stretched per band (2nd-98th percentile). Click up to three points to compare spectra.</p>
          </div>
          <div>
            {pins.length === 0 || !cube ? <div className="chart-empty" style={{ minHeight: 220 }}>{cube ? "Click the image to sample a spectrum" : "Loading frame..."}</div> : (
              <>
                <XYChart x={wl} xLabel="Wavelength (nm)" height={250} format={(v) => d3.format(",.0f")(v)}
                  series={pins.map((p, i) => ({ id: `${p.x},${p.y}`, label: `Point ${i + 1} (${p.x}, ${p.y})`, color: PIN_COLORS[i], values: spectrum(p), points: true }))} />
                <Legend items={pins.map((p, i) => ({ label: `Point ${i + 1}`, color: PIN_COLORS[i] }))} />
                <button className="btn-ghost" onClick={() => setPins([])}>Clear points</button>
              </>
            )}
            <p className="small muted" style={{ marginTop: 8 }}>Values are raw counts ({f.scale}), 3 x 3 pixel mean. They are not reflectance: exposure changes between frames.</p>
          </div>
        </div>
      )}
    </Frame>
  );
}
