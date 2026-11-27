import * as d3 from "d3";
import { useEffect, useMemo, useRef, useState } from "react";
import { IndexCanvas, PaletteLegend } from "../charts/IndexImage";
import { badMask, COMPOSITES, computeIndex, Cube, FAMILY_LABEL, FAMILY_PALETTE, Family, INDEX_BY_NAME, INDICES, indexOptionsGrouped, indexPalette, nearestBand, PALETTES, quantileRange, TRUSTED_INDICES } from "../lib/indexmath";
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
interface ImageRef { window: string[]; ref_reflectance: number; ref_counts: Record<string, number[]>; season_range: Record<string, [number, number]> }
interface Spectra { wavelengths: number[]; days: string[]; cameras: Record<string, { waterfall_pct: (number | null)[][]; monthly_shape: Record<string, (number | null)[]>; brightness: (number | null)[] }> }

const PIN_COLORS = ["var(--cat-1)", "var(--cat-2)", "var(--cat-4)"];

// colour maps for single bands: a band is one brightness value per pixel, so any sequential map works
const BAND_PALETTES: Record<string, { label: string; fn: (t: number) => string }> = {
  turbo: { label: "Turbo", fn: d3.interpolateTurbo },
  viridis: { label: "Viridis", fn: d3.interpolateViridis },
  inferno: { label: "Inferno", fn: d3.interpolateInferno },
  spectral: { label: "Spectral", fn: (t) => d3.interpolateSpectral(1 - t) },
  grey: { label: "Grey", fn: (t) => d3.interpolateGreys(1 - t) },
};
const lutOf = (fn: (t: number) => string) => d3.range(256).map((i) => { const c = d3.rgb(fn(i / 255)); return [c.r, c.g, c.b] as [number, number, number]; });
function paintBand(img: ImageData, cube: Cube, b: number, plane: number, lo: number, hi: number, lut: [number, number, number][]) {
  const span = hi - lo || 1;
  for (let p = 0; p < plane; p++) {
    const k = Math.max(0, Math.min(255, Math.round(((cube.data[b * plane + p] - lo) / span) * 255)));
    const c = lut[k]; img.data[p * 4] = c[0]; img.data[p * 4 + 1] = c[1]; img.data[p * 4 + 2] = c[2]; img.data[p * 4 + 3] = 255;
  }
}

// all 25 bands of one frame at once, each in the same colour map; click one to open it above
function BandGrid({ cube, wl, stretch, pal, band, setBand }: { cube: Cube; wl: number[]; stretch: [number, number][]; pal: string; band: number; setBand: (b: number) => void }) {
  const refs = useRef<(HTMLCanvasElement | null)[]>([]);
  useEffect(() => {
    const lut = lutOf(BAND_PALETTES[pal].fn); const plane = cube.width * cube.height;
    refs.current.forEach((cv, b) => {
      if (!cv) return;
      cv.width = cube.width; cv.height = cube.height;
      const ctx = cv.getContext("2d")!; const img = ctx.createImageData(cube.width, cube.height);
      paintBand(img, cube, b, plane, stretch[b][0], stretch[b][1], lut); ctx.putImageData(img, 0, 0);
    });
  }, [cube, stretch, pal]);
  return (
    <div className="band-grid" role="group" aria-label="All 25 bands">
      {d3.range(cube.bands).map((b) => (
        <button key={b} className={`band-tile${b === band ? " on" : ""}`} onClick={() => setBand(b)} title={`Show band B${String(b).padStart(2, "0")}, ${wl[b]} nm`}>
          <canvas ref={(el) => { refs.current[b] = el; }} />
          <span>{wl[b]} nm</span>
        </button>
      ))}
    </div>
  );
}

export function SpectraPage() {
  const { data, error } = useAll<{ frames: SampleFrame[]; spec: Spectra; ref: ImageRef }>({ frames: "sample_frames.json", spec: "spectra.json", ref: "image_ref.json" });
  const [cam, setCam] = useState("245");
  const [view, setView] = useState<ViewState>({ fi: 0, mode: "index", index: "NDRE", composite: "cir" });
  const frames = useMemo(() => (data ? [...data.frames].sort((a, b) => (a.camera + a.time).localeCompare(b.camera + b.time)) : []), [data]);
  useEffect(() => {   // open the viewer on a leaf-on frame of camera 246 when there is one
    const i = leafOnFrame(frames);
    if (i >= 0) setView((v) => ({ ...v, fi: i }));
  }, [frames]);
  useThemeVersion();
  return (
    <>
      <PageHead title="Spectral explorer" lede="Look inside individual 25-band frames, then at how the canopy's spectral shape changed through the season." />
      <Gate error={error} ready={!!data} what="spectra">{() => {
        const { spec, ref } = data!;
        const c = spec.cameras[cam];
        const months = Object.keys(c.monthly_shape).sort();
        const x = spec.days.map(dateOf);
        const { seq } = colorScales();
        const monthColor = (t: number) => seq(t);
        return (
          <>
            <SectionTitle title="Inside a frame" sub="Single example frames from the dataset, as bands, colour composites or index images" />
            <CubeViewer frames={frames} wl={spec.wavelengths} imgRef={ref} view={view} setView={setView} />

            <SectionTitle title="Index gallery" sub="One frame drawn as many indices at once; each family of indices has its own colour" />
            <IndexGallery frames={frames} imgRef={ref} onOpen={(fi, index) => { setView((v) => ({ ...v, fi, index, mode: "index" })); document.getElementById("frame-viewer")?.scrollIntoView({ behavior: "smooth", block: "start" }); }} />

            <SectionTitle title="Index images through the season" sub="One frame every two weeks, 24 January to 30 May, all taken close to 12:00 UTC, on one colour scale" />
            <SeasonStrip frames={frames} imgRef={ref} />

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

type Mode = "band" | "composite" | "index";
interface ViewState { fi: number; mode: Mode; index: string; composite: string }

/** Loads a sample frame once and keeps it for the session. */
function useCube(f: SampleFrame | undefined) {
  const [cube, setCube] = useState<Cube | null>(null);
  const [err, setErr] = useState<string>();
  useEffect(() => {
    if (!f) return;
    let live = true; setCube(null); setErr(undefined);
    fetchBinary(f.bin).then((b) => live && setCube({ data: new Uint16Array(b), width: f.width, height: f.height, bands: f.bands, camera: f.camera, max: f.max }))
      .catch((e) => live && setErr(String(e)));
    return () => { live = false; };
  }, [f]);
  return { cube, err };
}

/** A late-May frame of camera 246 if there is one, else the latest frame of camera 246, else the first frame. */
function leafOnFrame(frames: SampleFrame[]) {
  const may = frames.findIndex((fr) => fr.camera === "246" && fr.time >= "2026-05-15" && fr.time < "2026-06-01");
  if (may >= 0) return may;
  let best = -1;
  frames.forEach((fr, i) => { if (fr.camera === "246" && (best < 0 || fr.time > frames[best].time)) best = i; });
  return best >= 0 ? best : 0;
}
const frameLabel = (fr: SampleFrame) => `Cam ${fr.camera}, ${fr.time}`;
const fmtV = (v: number) => (Number.isFinite(v) ? d3.format(".3~g")(v) : "-");

function CubeViewer({ frames, wl, imgRef, view, setView }: { frames: SampleFrame[]; wl: number[]; imgRef: ImageRef; view: ViewState; setView: (f: (v: ViewState) => ViewState) => void }) {
  const fi = Math.min(view.fi, frames.length - 1);
  const f = frames[fi];
  const [band, setBand] = useState(10);
  const [bandPal, setBandPal] = useState("turbo");
  const [pal, setPal] = useState("auto");
  const [scale, setScale] = useState<"frame" | "season">("frame");
  const [hideBad, setHideBad] = useState(true);
  const [hover, setHover] = useState<{ x: number; y: number; v: number } | null>(null);
  const [pins, setPins] = useState<{ x: number; y: number }[]>([]);
  const { cube, err } = useCube(f);
  useEffect(() => setPins([]), [f]);
  const canvas = useRef<HTMLCanvasElement>(null);
  const plane = f.width * f.height;
  const stretch = useMemo(() => {
    if (!cube) return null;
    return d3.range(f.bands).map((b) => {
      const s = Array.from(cube.data.subarray(b * plane, (b + 1) * plane)).sort((p, q) => p - q);
      return [s[Math.floor(s.length * 0.02)], s[Math.floor(s.length * 0.98)]] as [number, number];
    });
  }, [cube, f.bands, plane]);
  const refCounts = imgRef.ref_counts[f.camera];
  const mask = useMemo(() => (cube ? badMask(cube) : undefined), [cube]);
  const values = useMemo(() => (cube && refCounts && view.mode === "index" ? computeIndex(cube, view.index, refCounts, imgRef.ref_reflectance) : null), [cube, refCounts, view.mode, view.index, imgRef.ref_reflectance]);
  const domain = useMemo<[number, number]>(() => {
    if (!values) return [0, 1];
    const sr = imgRef.season_range[view.index];
    return scale === "season" && sr ? sr : quantileRange(values, mask);
  }, [values, mask, scale, imgRef.season_range, view.index]);
  const palette = useMemo(() => indexPalette(view.index, pal), [view.index, pal]);
  const comp = COMPOSITES.find((c) => c.id === view.composite) ?? COMPOSITES[0];

  useEffect(() => {
    if (view.mode === "index") return;
    const cv = canvas.current; if (!cv || !cube || !stretch) return;
    cv.width = f.width; cv.height = f.height;
    const ctx = cv.getContext("2d")!; const img = ctx.createImageData(f.width, f.height);
    if (view.mode === "band") {
      paintBand(img, cube, band, plane, stretch[band][0], stretch[band][1], lutOf(BAND_PALETTES[bandPal].fn));
      ctx.putImageData(img, 0, 0);
      pins.forEach((pt, i) => { ctx.strokeStyle = getComputedStyle(cv).getPropertyValue(PIN_COLORS[i].slice(4, -1)) || "#fff"; ctx.lineWidth = 1.5; ctx.strokeRect(pt.x - 2.5, pt.y - 2.5, 5, 5); });
      return;
    }
    const ch = comp.bands.map((nm) => nearestBand(nm));
    for (let p = 0; p < plane; p++) {
      for (let k = 0; k < 3; k++) {
        const b = ch[k], [lo, hi] = stretch[b];
        img.data[p * 4 + k] = Math.max(0, Math.min(255, ((cube.data[b * plane + p] - lo) / (hi - lo || 1)) * 255));
      }
      img.data[p * 4 + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    pins.forEach((pt, i) => { ctx.strokeStyle = getComputedStyle(cv).getPropertyValue(PIN_COLORS[i].slice(4, -1)) || "#fff"; ctx.lineWidth = 1.5; ctx.strokeRect(pt.x - 2.5, pt.y - 2.5, 5, 5); });
  }, [cube, stretch, band, bandPal, view.mode, comp, pins, f.width, f.height, plane]);

  const spectrum = (pt: { x: number; y: number }) => d3.range(f.bands).map((b) => {
    let s = 0, n = 0;
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const xx = pt.x + dx, yy = pt.y + dy;
      if (xx >= 0 && yy >= 0 && xx < f.width && yy < f.height) { s += cube!.data[b * plane + yy * f.width + xx]; n++; }
    }
    return s / n;
  });
  const pick = (pt: { x: number; y: number }) => setPins((p) => [...p, pt].slice(-3));
  const def = INDEX_BY_NAME.get(view.index);
  const idxTable = values && view.mode === "index" ? (() => {
    const rows: Record<string, unknown>[] = [];
    for (let y = 0; y < f.height; y += 4) for (let x = 0; x < f.width; x += 4) {
      const v = values[y * f.width + x];
      rows.push({ x, y, [view.index]: Number.isFinite(v) && !(mask && mask[y * f.width + x]) ? +v.toFixed(5) : null });
    }
    return rows;
  })() : [];
  return (
    <Frame id="frame-viewer" title="Frame viewer" subtitle={`${f.file}, camera ${f.camera}, ${f.time} UTC, ${f.source_type === "mosaic8" ? "8-bit source, scaled x4" : "10-bit source"}`} prov="sample"
      source={view.mode === "index" ? `raw frame from the dataset; index from the same formulas as the index tables, counts relative to ${imgRef.window[0]} to ${imgRef.window[1]}` : "raw frame from the dataset; demosaicked with the pipeline's 5 x 5 layout, 2 x 2 averaged"}
      table={view.mode === "index" ? { rows: idxTable, file: `${view.index}_${f.file.replace(/\.[a-z]+$/, "")}_every4px.csv` } : undefined}
      toolbar={<>
        <Select label="Frame" value={String(fi)} onChange={(v) => setView((s) => ({ ...s, fi: +v }))} options={frames.map((fr, i) => ({ value: String(i), label: frameLabel(fr), group: `Camera ${fr.camera}` }))} />
        <Seg label="Display" value={view.mode} onChange={(m) => setView((s) => ({ ...s, mode: m }))} options={[{ value: "index", label: "Index image" }, { value: "composite", label: "Colour composite" }, { value: "band", label: "Single band" }]} />
        {view.mode === "index" && <Select label="Index" value={view.index} onChange={(v) => setView((s) => ({ ...s, index: v }))} options={indexOptionsGrouped()} />}
        {view.mode === "index" && <Select label="Colours" value={pal} onChange={setPal} options={[{ value: "auto", label: `By family (${def ? PALETTES[FAMILY_PALETTE[def.family]].label : "auto"})` }, ...Object.entries(PALETTES).map(([k, p]) => ({ value: k, label: p.label }))]} />}
        {view.mode === "index" && <Seg label="Colour scale" value={scale} onChange={setScale} options={[{ value: "frame", label: "This frame" }, { value: "season", label: "Season range" }]} />}
        {view.mode === "band" && <Select label="Colours" value={bandPal} onChange={setBandPal} options={Object.entries(BAND_PALETTES).map(([k, p]) => ({ value: k, label: p.label }))} />}
        {view.mode === "composite" && <Select label="Composite" value={view.composite} onChange={(v) => setView((s) => ({ ...s, composite: v }))} options={COMPOSITES.map((c) => ({ value: c.id, label: c.label }))} />}
      </>}>
      {err ? <div className="chart-empty">Could not load frame: {err}</div> : (
        <div className="cube">
          <div>
            {view.mode === "index" ? (
              !cube || !values ? <div className="chart-empty" style={{ minHeight: 220 }}>{!refCounts ? "No reference counts for this camera in image_ref.json." : "Loading frame..."}</div> : (
                <>
                  <IndexCanvas cube={cube} values={values} domain={domain} palette={palette} mask={hideBad ? mask : undefined} label={`${view.index} image of ${f.file}`}
                    onPixel={setHover} onPick={pick} pins={pins} pinColors={PIN_COLORS} />
                  <div className="index-readout">
                    <PaletteLegend fn={palette} lo={domain[0]} hi={domain[1]} label={view.index} />
                    <span className="small">{hover ? <>Pixel ({hover.x}, {hover.y}): <b>{fmtV(hover.v)}</b></> : <span className="muted">Hover the image to read values</span>}</span>
                  </div>
                  <p className="small muted">
                    {def && <>{FAMILY_LABEL[def.family]} index{def.reliability !== "trusted" ? <>, <b>{def.reliability}</b> on uncalibrated data</> : ", trusted for trends"}. </>}
                    {scale === "frame" ? "Colours stretched over this frame (2nd to 98th percentile)." : "Colours fixed to the range the tiles cover over the whole season, so frames can be compared."}{" "}
                    <label className="inline-check"><input type="checkbox" checked={hideBad} onChange={(e) => setHideBad(e.target.checked)} /> grey out saturated and dark pixels</label>
                  </p>
                </>
              )
            ) : (
              <>
                <canvas ref={canvas} aria-label="Frame image; click to sample a spectrum" onClick={(e) => {
                  if (!cube) return;
                  const r = e.currentTarget.getBoundingClientRect();
                  pick({ x: Math.floor(((e.clientX - r.left) / r.width) * f.width), y: Math.floor(((e.clientY - r.top) / r.height) * f.height) });
                }} />
                {view.mode === "band" ? (
                  <>
                    <PaletteLegend fn={BAND_PALETTES[bandPal].fn} lo={stretch ? stretch[band][0] : 0} hi={stretch ? stretch[band][1] : 1} label={`B${String(band).padStart(2, "0")} counts`} />
                    <label className="range"><span>Band B{String(band).padStart(2, "0")}, <b>{wl[band]} nm</b></span>
                      <input type="range" min={0} max={f.bands - 1} value={band} onChange={(e) => setBand(+e.target.value)} aria-label="Band" /></label>
                    {cube && stretch && <BandGrid cube={cube} wl={wl} stretch={stretch} pal={bandPal} band={band} setBand={setBand} />}
                  </>
                ) : <p className="small muted" style={{ marginTop: 8 }}>{comp.note}</p>}
                <p className="small muted">Contrast stretched per band (2nd-98th percentile).</p>
              </>
            )}
            <p className="small muted">Click up to three points to compare their spectra.</p>
          </div>
          <div>
            {pins.length === 0 || !cube ? <div className="chart-empty" style={{ minHeight: 220 }}>{cube ? "Click the image to sample a spectrum" : "Loading frame..."}</div> : (
              <>
                <XYChart x={wl} xLabel="Wavelength (nm)" height={250} format={(v) => d3.format(",.0f")(v)}
                  series={pins.map((p, i) => ({ id: `${p.x},${p.y}`, label: `Point ${i + 1} (${p.x}, ${p.y})`, color: PIN_COLORS[i], values: spectrum(p), points: true }))} />
                <Legend items={pins.map((p, i) => ({ label: `Point ${i + 1}${values ? `, ${view.index} ${fmtV(values[p.y * f.width + p.x])}` : ""}`, color: PIN_COLORS[i] }))} />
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

const GALLERY_SETS: { value: string; label: string; names: () => string[] }[] = [
  { value: "trusted", label: "Trusted (14)", names: () => TRUSTED_INDICES },
  ...(Object.keys(FAMILY_LABEL) as Family[]).map((fam) => ({ value: fam, label: FAMILY_LABEL[fam], names: () => INDICES.filter((d) => d.family === fam).map((d) => d.name) })),
  { value: "all", label: "All 36", names: () => INDICES.map((d) => d.name) },
];

function IndexGallery({ frames, imgRef, onOpen }: { frames: SampleFrame[]; imgRef: ImageRef; onOpen: (fi: number, index: string) => void }) {
  const [fi, setFi] = useState(Math.max(0, leafOnFrame(frames)));
  const [set, setSet] = useState("trusted");
  const f = frames[fi];
  const { cube, err } = useCube(f);
  const mask = useMemo(() => (cube ? badMask(cube) : undefined), [cube]);
  const names = (GALLERY_SETS.find((g) => g.value === set) ?? GALLERY_SETS[0]).names();
  const refCounts = imgRef.ref_counts[f.camera];
  const items = useMemo(() => (cube && refCounts ? names.map((n) => {
    const v = computeIndex(cube, n, refCounts, imgRef.ref_reflectance);
    return { name: n, values: v, domain: quantileRange(v, mask), palette: indexPalette(n) };
  }) : []), [cube, refCounts, names.join(","), mask, imgRef.ref_reflectance]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Frame title="Index gallery" subtitle={`${f.file}, camera ${f.camera}, ${f.time} UTC; each image stretched over its own 2nd to 98th percentile`} prov="sample"
      source="raw frame from the dataset; indices computed in the browser with the pipeline's formulas"
      toolbar={<>
        <Select label="Frame" value={String(fi)} onChange={(v) => setFi(+v)} options={frames.map((fr, i) => ({ value: String(i), label: frameLabel(fr), group: `Camera ${fr.camera}` }))} />
        <Select label="Indices" value={set} onChange={setSet} options={GALLERY_SETS.map((g) => ({ value: g.value, label: g.label }))} />
      </>}
      table={{ rows: items.map((it) => ({ index: it.name, family: INDEX_BY_NAME.get(it.name)?.family, reliability: INDEX_BY_NAME.get(it.name)?.reliability, p2: +it.domain[0].toFixed(5), p98: +it.domain[1].toFixed(5) })), file: `index_gallery_${f.file.replace(/\.[a-z]+$/, "")}.csv` }}>
      {err ? <div className="chart-empty">Could not load frame: {err}</div> : !cube ? <div className="chart-empty" style={{ minHeight: 200 }}>Loading frame...</div> : (
        <>
          <div className="index-gallery">
            {items.map((it) => {
              const d = INDEX_BY_NAME.get(it.name)!;
              return (
                <button key={it.name} className="index-tile" onClick={() => onOpen(frames.indexOf(f), it.name)} title={`Open ${it.name} in the frame viewer`}>
                  <IndexCanvas cube={cube} values={it.values} domain={it.domain} palette={it.palette} mask={mask} label={`${it.name} image`} />
                  <span className="index-tile-head"><b>{it.name}</b>{d.reliability !== "trusted" && <span className={`badge ${d.reliability === "unreliable" ? "bad" : "warn"}`}>{d.reliability}</span>}</span>
                  <PaletteLegend fn={it.palette} lo={it.domain[0]} hi={it.domain[1]} compact />
                </button>
              );
            })}
          </div>
          <div className="family-key">
            {(Object.keys(FAMILY_LABEL) as Family[]).map((fam) => (
              <span key={fam}><span className="fam-swatch" style={{ background: `linear-gradient(90deg, ${PALETTES[FAMILY_PALETTE[fam]].fn(0.15)}, ${PALETTES[FAMILY_PALETTE[fam]].fn(0.9)})` }} />{FAMILY_LABEL[fam]}</span>
            ))}
          </div>
          <p className="small muted">Click an image to open it in the frame viewer. Grey pixels are saturated or almost black. Light means low and dark means high in every colour; the colour itself tells you the family.</p>
        </>
      )}
    </Frame>
  );
}

function SeasonStrip({ frames, imgRef }: { frames: SampleFrame[]; imgRef: ImageRef }) {
  const [cam, setCam] = useState("246");
  const [index, setIndex] = useState("NDRE");
  const [scale, setScale] = useState<"season" | "pooled">("season");
  const list = frames.filter((fr) => fr.camera === cam);
  const [cubes, setCubes] = useState<(Cube | null)[]>([]);
  useEffect(() => {
    let live = true; setCubes(list.map(() => null));
    list.forEach((fr, i) => fetchBinary(fr.bin).then((b) => live && setCubes((c) => { const n = [...c]; n[i] = { data: new Uint16Array(b), width: fr.width, height: fr.height, bands: fr.bands, camera: fr.camera, max: fr.max }; return n; })).catch(() => undefined));
    return () => { live = false; };
  }, [cam, frames]); // eslint-disable-line react-hooks/exhaustive-deps
  const refCounts = imgRef.ref_counts[cam];
  const items = useMemo(() => cubes.map((c) => (c && refCounts ? { cube: c, values: computeIndex(c, index, refCounts, imgRef.ref_reflectance), mask: badMask(c) } : null)), [cubes, index, refCounts, imgRef.ref_reflectance]);
  const domain = useMemo<[number, number]>(() => {
    const sr = imgRef.season_range[index];
    if (scale === "season" && sr) return sr;
    const all = items.filter(Boolean).map((it) => quantileRange(it!.values, it!.mask));
    return all.length ? [d3.median(all, (r) => r[0]) ?? 0, d3.median(all, (r) => r[1]) ?? 1] : [0, 1];
  }, [items, scale, imgRef.season_range, index]);
  const palette = indexPalette(index);
  const medians = items.map((it) => {
    if (!it) return null;
    const a: number[] = []; it.values.forEach((v, i) => { if (!it.mask[i] && Number.isFinite(v)) a.push(v); });
    return a.length ? d3.median(a) ?? null : null;
  });
  return (
    <Frame title={`${index} through the season, camera ${cam}`} subtitle="Every image uses the same colours, so a darker image means a higher index value" prov="sample"
      source={`raw frames from the dataset; counts relative to ${imgRef.window[0]} to ${imgRef.window[1]}`}
      toolbar={<>
        <Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
        <Select label="Index" value={index} onChange={setIndex} options={indexOptionsGrouped()} />
        <Seg label="Colour scale" value={scale} onChange={setScale} options={[{ value: "season", label: "Season range" }, { value: "pooled", label: "These frames" }]} />
      </>}
      table={{ rows: list.map((fr, i) => ({ frame: fr.file, time_utc: fr.time, [`${index}_pixel_median`]: medians[i] == null ? null : +(medians[i] as number).toFixed(5) })), file: `${index}_season_${cam}.csv` }}>
      {list.length < 2 ? <div className="chart-empty">Only {list.length} example frame for this camera. Refresh the example frames to see the season (see the README).</div> : (
        <>
          <div className="season-strip">
            {list.map((fr, i) => (
              <figure key={fr.file}>
                {items[i] ? <IndexCanvas cube={items[i]!.cube} values={items[i]!.values} domain={domain} palette={palette} mask={items[i]!.mask} label={`${index} on ${fr.time}`} />
                  : <div className="chart-empty" style={{ minHeight: 80 }}>Loading...</div>}
                <figcaption><b>{fr.time.slice(0, 10)}</b> <span className="muted">{fr.time.slice(11)} UTC</span>{medians[i] != null && <span className="muted">, median {fmtV(medians[i] as number)}</span>}</figcaption>
              </figure>
            ))}
          </div>
          <PaletteLegend fn={palette} lo={domain[0]} hi={domain[1]} label={index} />
          {medians.filter((m) => m != null).length >= 2 && (
            <div style={{ marginTop: 12 }}>
              <XYChart x={list.map((fr) => +new Date(fr.time.slice(0, 10) + "T00:00:00Z"))} height={200} yLabel={`${index}, frame median`}
                xFormat={(v) => d3.utcFormat("%d %b")(new Date(v))} format={(v) => fmtV(v)}
                series={[{ id: cam, label: `Camera ${cam}`, color: camColor(cam), values: medians, points: true }]} />
            </div>
          )}
          <p className="small muted" style={{ marginTop: 6 }}>Frames two weeks apart at the same time of day, so the strip and the line read as a time series. They are still single frames: weather and exposure on the day still matter, and the index tables use many frames per day.</p>
        </>
      )}
    </Frame>
  );
}
