import { useMemo, useState } from "react";
import { CamLabel, Frame, PageHead, SectionTitle, Seg } from "../components/ui";
import { TileMap } from "../charts/TileMap";
import { Catalog, TilesFile } from "../lib/data";
import { Gate, useAll } from "./shared";

/** Indices whose formula names a band, by nearest band centre. */
export function bandsUsed(formula: string, wl: number[]): number[] {
  const out = new Set<number>();
  for (const m of formula.matchAll(/R(\d{3})/g)) {
    const nm = +m[1];
    out.add(wl.reduce((best, w, i) => (Math.abs(w - nm) < Math.abs(wl[best] - nm) ? i : best), 0));
  }
  return [...out];
}

function DesignSchematic() {
  // Illustrative only: three groups of three ~30 m patches. Not a map; the real layout is not reproduced here.
  const groups = [
    { label: "Elevated CO₂", sub: "+150 ppm", cls: "e" },
    { label: "Infrastructure control", sub: "towers, ambient air", cls: "c" },
    { label: "Undisturbed", sub: "no infrastructure", cls: "u" },
  ];
  return (
    <svg viewBox="0 0 540 170" className="schematic" role="img" aria-label="Schematic: three groups of three forest patches">
      {groups.map((g, gi) => (
        <g key={g.cls} transform={`translate(${20 + gi * 180},0)`}>
          {[0, 1, 2].map((k) => (
            <g key={k} transform={`translate(${30 + k * 52},${k === 1 ? 46 : 70})`}>
              <circle r={22} className={`patch ${g.cls}`} />
              {g.cls !== "u" && [0, 60, 120, 180, 240, 300].map((a) => <circle key={a} r={2.2} cx={22 * Math.cos((a * Math.PI) / 180)} cy={22 * Math.sin((a * Math.PI) / 180)} className="tower" />)}
            </g>
          ))}
          <text x={82} y={128} textAnchor="middle" className="s-label">{g.label}</text>
          <text x={82} y={146} textAnchor="middle" className="s-sub">{g.sub}</text>
        </g>
      ))}
    </svg>
  );
}

export function ExperimentPage() {
  const { data, error } = useAll<{ tiles: TilesFile; cat: Catalog; spec: { wavelengths: number[] } }>({ tiles: "tiles.json", cat: "catalog.json", spec: "spectra.json" });
  const [cam, setCam] = useState("245");
  const [band, setBand] = useState<number | null>(null);
  return (
    <>
      <PageHead title="Experiment & sensor" lede="What is being measured, with what instrument, and what is still unknown about how the images map onto the experiment." />
      <div className="grid g2">
        <Frame title="The BIFoR FACE design" subtitle="Nine forest patches of about 30 m diameter in mature oak woodland" prov="illustrative"
          foot="Schematic only. Patch positions and which patches each camera sees are not shown because they are not yet known.">
          <DesignSchematic />
          <dl className="kv" style={{ marginTop: 10 }}>
            <dt>Treatment</dt><dd>3 patches with CO₂ raised about 150 ppm above ambient (free-air enrichment, since 2017)</dd>
            <dt>Controls</dt><dd>3 infrastructure controls with the same towers and ambient air; 3 undisturbed patches</dd>
            <dt>Unit of replication</dt><dd>The patch, so n = 3 per group: any treatment test is low-powered</dd>
          </dl>
        </Frame>
        <Frame title="The instrument" subtitle="Two fixed snapshot hyperspectral cameras, IDs 245 and 246" prov="reference" source="Pipeline README, data inspection">
          <dl className="kv">
            <dt>Sensor</dt><dd>25-band snapshot mosaic (5 x 5 filter pattern), Photonfocus</dd>
            <dt>Spectral range</dt><dd>665-975 nm, about 12.9 nm between band centres (B00...B24)</dd>
            <dt>Raw frame</dt><dd>1088 x 2048 px mosaic, unpacked into a cube of 25 bands of 217 x 409 px</dd>
            <dt>Period</dt><dd>1 January - 3 June 2026, around the clock; median gap between frames 10.4-11.6 minutes</dd>
            <dt>File formats</dt><dd>Raw TIFF, PNG and pre-built cubes; cubes are identical to raw (200 of 200 pairs) and redundant</dd>
            <dt>Bit depth</dt><dd>8-bit mosaics until 10 March, 10-bit after; 8-bit scaled x4</dd>
            <dt>Exposure</dt><dd>Automatic, not logged per frame: values are relative, not reflectance</dd>
            <dt>Clock</dt><dd>Timestamps treated as UTC (to be confirmed by BIFoR)</dd>
          </dl>
          <div className="callout warn" style={{ marginTop: 12 }}><b>Assumption.</b> The band map B00 = 665 nm ... B24 = 975 nm is supported by the data but not yet confirmed against the sensor's calibration file.</div>
        </Frame>
      </div>

      <Gate error={error} ready={!!data} what="sensor bands">{() => {
        const { tiles, cat, spec } = data!;
        const wl = spec.wavelengths;
        return <Bands wl={wl} cat={cat} band={band} setBand={setBand} tiles={tiles} cam={cam} setCam={setCam} />;
      }}</Gate>
    </>
  );
}

function Bands({ wl, cat, band, setBand, tiles, cam, setCam }: { wl: number[]; cat: Catalog; band: number | null; setBand: (b: number | null) => void; tiles: TilesFile; cam: string; setCam: (c: string) => void }) {
  const usage = useMemo(() => cat.entries.filter((e) => e.formula).map((e) => ({ e, b: bandsUsed(e.formula, wl) })), [cat, wl]);
  const counts = wl.map((_, i) => usage.filter((u) => u.b.includes(i) && u.e.reliability === "trusted").length);
  const all = wl.map((_, i) => usage.filter((u) => u.b.includes(i)).length);
  const maxC = Math.max(...all, 1);
  const sel = band ?? null;
  const users = sel == null ? [] : usage.filter((u) => u.b.includes(sel));
  const list = tiles.tiles[cam];
  const values = new Map(list.map((t) => [t.id, t.retention] as [number, number]));
  return (
    <>
      <SectionTitle title="Bands and the indices that use them" sub="Bar height: number of catalogue indices reading the band; accent-coloured part = trusted indices" />
      <Frame title="25 band centres" subtitle="Select a band to list the indices that use it" prov="reference" source="BIFOR_Final_Indices_Reference.docx; formulas mapped to the nearest band centre">
        <div className="band-chart" role="listbox" aria-label="Bands">
          {wl.map((w, i) => (
            <button key={w} role="option" aria-selected={sel === i} className="band-col" onClick={() => setBand(sel === i ? null : i)} title={`B${String(i).padStart(2, "0")}, ${w} nm, ${all[i]} indices (${counts[i]} trusted)`}>
              <span className="bar-wrap"><span className="bar all" style={{ height: `${(all[i] / maxC) * 100}%` }}><span className="bar trusted" style={{ height: `${all[i] ? (counts[i] / all[i]) * 100 : 0}%` }} /></span></span>
              <span className="nm">{w}</span>
            </button>
          ))}
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>Wavelength (nm), B00 at left, B24 at right, the red edge spans roughly 690-750 nm, the water feature sits near 960 nm</div>
        <div style={{ marginTop: 12, minHeight: 44 }}>
          {sel == null ? <p className="small muted">No band selected.</p> : (
            <p className="small"><b>B{String(sel).padStart(2, "0")}, {wl[sel]} nm</b> is used by {users.length} {users.length === 1 ? "index" : "indices"}: {users.map((u, k) => <span key={u.e.key}>{k ? ", " : ""}<a href={`#/indices?k=${u.e.key}`}>{u.e.label}</a></span>)}{users.length === 0 && "none"}.</p>
          )}
        </div>
      </Frame>

      <SectionTitle title="What each camera sees" sub="Real frames with the automatic canopy tiles" />
      <Frame title={<>Canopy tiles over a real frame</>} subtitle="Each square is a 24 x 24 px tile; colour = share of frames kept after QC; dashed red = tile dropped"
        prov="result" source="tile_qc.csv, roi_<camera>.csv"
        toolbar={<Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />}
        table={{ rows: list.map((t) => ({ ...t })), file: `tiles_${cam}.csv` }}>
        <TileMap tiles={list} values={values} background={`img/scene_${cam}.png`} label="Frames kept" domain={[0, 1]} format={(v) => `${Math.round(v * 100)} %`} />
        <p className="small muted" style={{ marginTop: 8 }}>Camera {cam}: {list.filter((t) => t.good).length} of {list.length} tiles kept. Towers, poles and shadowed areas were excluded before tiling. Tiles are not yet labelled by patch or treatment.</p>
      </Frame>
    </>
  );
}
