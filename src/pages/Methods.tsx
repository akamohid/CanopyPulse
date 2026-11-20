import * as d3 from "d3";
import { useMemo, useState } from "react";
import { CamLabel, DataTable, Frame, Icon, PageHead, SectionTitle, Select } from "../components/ui";
import { Legend, LineChart } from "../charts/LineChart";
import { camColor, dataUrl, Provenance } from "../lib/data";
import { fmtNum } from "../lib/format";
import { Gate, useAll } from "./shared";

interface Manifest { generated: string; files: Record<string, { provenance: Provenance; source: string; bytes: number }> }

const STEPS: { cmd: string; title: string; text: string }[] = [
  { cmd: "inventory", title: "Inventory & QC", text: "Reads every image, classifies it by content, flags dark, saturated and non-mosaic frames, keeps one usable image per timestamp." },
  { cmd: "check-8bit", title: "8-bit check", text: "25-position mosaic pattern test on early frames; 8-bit counts scaled x4 to 10-bit equivalents." },
  { cmd: "daily-summary", title: "Daily summary", text: "Coverage, first and last light, and the 10:00-14:00 UTC analysis window." },
  { cmd: "track-shift", title: "Camera movement", text: "Daily phase-correlation shift against 15 April; tile masks follow it." },
  { cmd: "auto-rois", title: "Canopy tiles", text: "Automatic 24 x 24 px tiles with towers, poles and shadow excluded." },
  { cmd: "roi-spectra", title: "Tile spectra", text: "Median 25-band spectrum per tile and frame (610,472 rows)." },
  { cmd: "tile-qc", title: "Tile QC", text: "Drops sky and clipped tiles; writes the daily tile table." },
  { cmd: "indices", title: "Indices", text: "36 columns from the BIFOR reference, relative to 15 Mar-15 Apr; 9 flagged unreliable." },
  { cmd: "phenology", title: "Phenology", text: "Scene curve, change-point onset, tile-specific rise." },
  { cmd: "intraday_ts.py", title: "Dense stage", text: "Within-day sun-elevation response for all 36 indices; every frame moved to a reference elevation." },
  { cmd: "advanced_ts.py", title: "Factor model", text: "Shared factor x tile loading + residual; Kalman smoother, zones, Moran's I." },
  { cmd: "ts_models.py", title: "Models", text: "Gaussian process, rolling-origin comparison, global LSTM for 36 columns." },
  { cmd: "canopy_all_indices.ps1", title: "All indices", text: "Re-runs sun-angle adjustment, factor model, phenology, GP and the LSTM runs for every index column." },
];

const LIMITS = [
  "No dark or white reference frames: index values are relative to 15 March-15 April and show trends, not absolute values.",
  "The shared scene curve cannot be separated from sky and atmosphere without weather data or a reference target.",
  "Tiles are fixed image regions, not trees or experimental patches; array and treatment labels are still missing.",
  "One season only; neighbouring forecast windows overlap and both cameras share the same weather.",
  "The band map is supported by the data but not confirmed against the sensor's filter file.",
  "Sun elevation uses approximate site coordinates (52.80 N, 2.30 W).",
];

export function MethodsPage() {
  const { data, error } = useAll<{ man: Manifest }>({ man: "manifest.json" });
  return (
    <>
      <PageHead title="Methods & data" lede="How the results were produced, every dataset this dashboard reads, and a way to plot your own index table with the same charts." />
      <SectionTitle title="Pipeline steps" sub="Commands of canopy_pipeline.py and companion scripts, in run order" />
      <section className="card" aria-label="Pipeline steps">
        <ol className="steps">
          {STEPS.map((s, i) => (
            <li key={s.cmd}><span className="n">{String(i + 1).padStart(2, "0")}</span><div><b>{s.title}</b> <code>{s.cmd}</code><p className="small muted">{s.text}</p></div></li>
          ))}
        </ol>
      </section>

      <div className="grid g2" style={{ marginTop: 18 }}>
        <section className="card card-pad" aria-label="Limitations">
          <h3 className="h3">Limitations</h3>
          <ul className="plain">{LIMITS.map((l) => <li key={l}>{l}</li>)}</ul>
        </section>
        <section className="card card-pad" aria-label="Reproduce">
          <h3 className="h3">Reproduce</h3>
          <p className="small">On the analysis PC (Windows, PowerShell), from the project folder, one command does everything: virtual environment, packages, the pipeline on every image, all analyses for all 36 indices (LSTM included), the dashboard data and the build. It resumes if interrupted.</p>
          <pre className="code">{`powershell -NoProfile -ExecutionPolicy Bypass -File .\\run_all.ps1 -DataDir "D:\\# Mohid-FYP\\Dataset" -Fresh`}</pre>
          <p className="small">Options: <code>-SkipLstm</code> (much faster), <code>-OutDir</code> to reuse an earlier results folder, <code>-Fresh</code> reruns every step from scratch (drop it to resume an interrupted run).</p>
          <p className="small muted">The pipeline scripts are in <code>pipeline/</code>; <code>run_all.ps1</code> and <code>run.txt</code> are in the project root.</p>
        </section>
      </div>

      <SectionTitle title="Datasets" sub="Every file the dashboard reads, with where it came from" />
      <Gate error={error} ready={!!data} what="manifest">{() => {
        const files = Object.entries(data!.man.files).map(([f, m]) => ({ file: f, ...m }));
        const main = files.filter((f) => !f.file.startsWith("indices/"));
        const idx = files.filter((f) => f.file.startsWith("indices/"));
        return (
          <Frame title="Data manifest" subtitle={`Generated ${data!.man.generated.replace("T", " ").replace("Z", "")} UTC, ${files.length} files, ${(d3.sum(files, (f) => f.bytes) / 1e6).toFixed(1)} MB`}
            prov="result" source="data/manifest.json">
            <DataTable flat rows={[...main, { file: `indices/*.json (${idx.length} files)`, provenance: "result", source: "indices_daily.csv, indices_daily_adj.csv", bytes: d3.sum(idx, (f) => f.bytes) }]}
              columns={[
                { key: "file", label: "File" },
                { key: "provenance", label: "Kind", fmt: (v) => ({ result: "Pipeline result", sample: "Example frame", reference: "Reference", illustrative: "Illustrative" } as Record<string, string>)[v as string] ?? String(v) },
                { key: "source", label: "Built from" },
                { key: "bytes", label: "Size", num: true, fmt: (v) => `${((v as number) / 1024).toFixed(0)} KB` },
              ]} />
            <p className="small muted" style={{ padding: "10px 2px 0" }}>Each file is JSON with a <code>provenance</code>, <code>source</code> and <code>note</code> alongside its <code>data</code>; the chips on every chart come from it. <a href={dataUrl("data/manifest.json")} target="_blank" rel="noreferrer">Open the manifest</a>.</p>
          </Frame>
        );
      }}</Gate>

      <SectionTitle title="Plot your own table" sub="Plug-and-play: the same chart components, your file" />
      <OwnData />

    </>
  );
}

function OwnData() {
  const [rows, setRows] = useState<d3.DSVRowArray<string> | null>(null);
  const [name, setName] = useState("");
  const [err, setErr] = useState<string>();
  const [col, setCol] = useState("");
  const [over, setOver] = useState(false);
  const load = (f: File) => {
    setErr(undefined);
    if (f.size > 60e6) { setErr("File is larger than 60 MB."); return; }
    f.text().then((t) => {
      const r = d3.csvParse(t);
      if (!r.columns.includes("day") || !r.columns.includes("camera")) { setErr("The file needs at least a 'day' and a 'camera' column (indices_daily.csv format)."); return; }
      const numeric = r.columns.filter((c) => !["camera", "roi_id", "day", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "n_frames"].includes(c) && r.slice(0, 50).some((x) => x[c] !== "" && Number.isFinite(+x[c]!)));
      if (!numeric.length) { setErr("No numeric index columns found."); return; }
      setRows(r); setName(f.name); setCol(numeric.includes("NDRE") ? "NDRE" : numeric[0]);
    }).catch((e) => setErr(String(e)));
  };
  const numericCols = useMemo(() => rows ? rows.columns.filter((c) => !["camera", "roi_id", "day", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "n_frames"].includes(c) && rows.slice(0, 50).some((x) => x[c] !== "" && Number.isFinite(+x[c]!))) : [], [rows]);
  const agg = useMemo(() => {
    if (!rows || !col) return null;
    const dayList = Array.from(new Set(rows.map((r) => r.day!.slice(0, 10)))).sort();
    const cams = Array.from(new Set(rows.map((r) => r.camera!))).sort();
    const by = d3.group(rows, (r) => r.camera!, (r) => r.day!.slice(0, 10));
    const stat = (c: string, q: number) => dayList.map((d) => { const v = (by.get(c)?.get(d) ?? []).map((r) => +r[col]!).filter(Number.isFinite).sort(d3.ascending); return v.length ? d3.quantileSorted(v, q) ?? null : null; });
    return { x: dayList.map((d) => new Date(d + "T00:00:00Z")), dayList, cams, series: cams.map((c) => ({ id: c, label: `Camera ${c}`, color: c === "245" || c === "246" ? camColor(c) : "var(--cat-3)", values: stat(c, 0.5), band: { lo: stat(c, 0.25), hi: stat(c, 0.75) } })) };
  }, [rows, col]);
  return (
    <Frame title={rows ? `Your file: ${name}` : "Load an index table"} subtitle={rows ? `${rows.length.toLocaleString("en-GB")} rows; scene median per camera and day, band = 25th-75th percentile` : "CSV in the pipeline's indices_daily.csv format: one row per camera, tile and day"}
      prov={rows ? undefined : "illustrative"}
      toolbar={rows ? <>
        <Select label="Column" value={col} onChange={setCol} options={numericCols.map((c) => ({ value: c, label: c }))} />
        <button className="btn-ghost" onClick={() => { setRows(null); setName(""); }}><Icon.reset /> Load another file</button>
      </> : undefined}
      table={agg ? { rows: agg.dayList.map((d, i) => ({ day: d, ...Object.fromEntries(agg.series.map((s) => [`cam${s.id}_median`, s.values[i]])) })), file: `${col}_scene_median.csv` } : undefined}>
      {!rows ? (
        <label className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) load(f); }}>
          <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) load(f); }} />
          <b>Drop a CSV here or click to choose one</b>
          <span className="small">Read in your browser only; nothing is uploaded. Required columns: <code>camera</code>, <code>day</code> and at least one numeric index column.</span>
          {err && <span className="small" style={{ color: "var(--bad)" }} role="alert">{err}</span>}
        </label>
      ) : agg && (
        <>
          <LineChart x={agg.x} series={agg.series} height={300} zero format={(v) => fmtNum(v)} />
          <Legend items={agg.series.map((s) => ({ label: s.label, color: s.color }))} />
          <p className="small muted">Plotted as loaded, without the pipeline's smoothing or QC. Cameras: <CamLabel c="245" /> <CamLabel c="246" /></p>
        </>
      )}
    </Frame>
  );
}
