import { useEffect, useMemo, useState } from "react";
import { CamLabel, DataTable, Frame, Icon, PageHead, Select, Seg, Tabs, Takeaways } from "../components/ui";
import { Legend, LineChart, type VRule } from "../charts/LineChart";
import { TileMap } from "../charts/TileMap";
import { indexPalette } from "../lib/indexmath";
import { camColor, IndexFile, TilesFile, useData } from "../lib/data";
import { reducedMotion, useParam } from "../lib/hooks";
import { dayOfYearToDate, fmtDay, fmtDayLong, fmtNum } from "../lib/format";
import { ALL, dateOf, days, Gate, indexOptions, relOf, useAll } from "./shared";

interface FactorRow { camera: string; index: string; tiles: number; onset_date: string | null; level_start: number; level_end: number; max_slope_per_day: number; loading_sd: number; moran_I: number; moran_p: number; zones: number; silhouette: number }
interface ZoneRow { index: string; camera: string; id: number; loading: number; resid_z: number; zone: number }
interface TilePh { index: string; camera: string; id: number; onset_doy: number | null; slope_z: number; amplitude: number }
interface Phen { camera_curve: { index: string; camera: string; onset_date: string; slope_per_day: number }[]; tiles: TilePh[]; gp_adj: { camera: string; index: string; onset_median: string; onset_5pct: string; onset_95pct: string; draws_crossing: string }[]; factor_raw: FactorRow[]; factor_adj: FactorRow[]; zones_raw: ZoneRow[]; zones_adj: ZoneRow[] }
interface Curve { days: string[]; factor: (number | null)[]; level: number[]; level_se: number[]; slope: number[]; slope_se: number[]; onset: string | null; moran_I: number; moran_p: number }

const ZONE_COLORS = ["", "var(--cat-1)", "var(--cat-3)", "var(--cat-4)", "var(--cat-2)"];
const camSeg = (v: string, set: (c: string) => void) => <Seg label="Camera" value={v} onChange={set} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />;

export function SpatialPage() {
  const base = useAll<{ tiles: TilesFile; ph: Phen }>({ tiles: "tiles.json", ph: "phenology.json" });
  const [idx, setIdx] = useParam("k", "WI_WBI");
  const [cam, setCam] = useParam("cam", "245");
  const [tab, setTab] = useParam("tab", "map");
  return (
    <>
      <PageHead title="Spatial & phenology" lede="When the canopy changed, and where. A scene-wide curve is separated from tile-by-tile differences, so something that affects the whole picture, like light or haze, is not mistaken for a pattern in the canopy." />
      <Gate error={base.error} ready={!!base.data} what="tiles">{() => {
        const ph = base.data!.ph;
        const gp = ph.gp_adj.filter((g) => g.index === "WI_WBI");
        const fa = ph.factor_adj;
        const sig = fa.filter((r) => r.moran_p <= 0.05).length;
        const zs = fa.map((r) => r.zones);
        return (
          <>
            <Takeaways items={[
              { label: "Spring onset, water index", value: gp.length ? gp.map((g) => fmtDay(dateOf(g.onset_median))).join(" / ") : "-", note: <>Cameras {gp.map((g) => g.camera).join(" / ")}, Gaussian-process estimate on the adjusted series.</> },
              { label: "Neighbouring tiles behave alike", value: `${sig} of ${fa.length}`, note: "Index and camera combinations with significant spatial clustering (Moran's I, p at most 0.05)." },
              { label: "Distinct canopy zones", value: zs.length ? `${Math.min(...zs)} to ${Math.max(...zs)}` : "-", note: "Groups of tiles that respond to the season in a similar way, per index and camera." },
            ]} />
            <div className="filters sticky-filters">
              <Select label="Index" value={idx} onChange={setIdx} options={indexOptions()} />
              {camSeg(cam, setCam)}
              {relOf(idx) === "unreliable" && <span className="small" style={{ color: "var(--bad)" }}>Unreliable without calibration: shown for completeness only</span>}
            </div>
            <Tabs label="Spatial views" value={tab} onChange={setTab} tabs={[
              { id: "map", label: "Season map", hint: "tiles through time" },
              { id: "factor", label: "Shared curve and zones", hint: "factor model" },
              { id: "onset", label: "Onset dates", hint: "all methods, all indices" },
            ]} />
            <div className="tabpanel" key={tab}>
              {tab === "map" && <TilePlayer idx={idx} cam={cam} tiles={base.data!.tiles} />}
              {tab === "factor" && <FactorView idx={idx} cam={cam} tiles={base.data!.tiles} ph={ph} />}
              {tab === "onset" && (
                <div className="stack">
                  <OnsetTable ph={ph} idx={idx} />
                  <TileOnset ph={ph} tiles={base.data!.tiles} cam={cam} />
                </div>
              )}
            </div>
          </>
        );
      }}</Gate>
    </>
  );
}

function TilePlayer({ idx, cam, tiles }: { idx: string; cam: string; tiles: TilesFile }) {
  const f = useData<IndexFile>(`indices/${idx}.json`);
  const [day, setDay] = useState(110);
  const [playing, setPlaying] = useState(false);
  const [view, setView] = useState<"value" | "diff">("diff");
  const [sel, setSel] = useState<number | null>(null);
  const n = f.data?.days.length ?? 0;
  useEffect(() => {
    if (!playing || !n) return;
    const t = setInterval(() => setDay((d) => { if (d >= n - 1) { setPlaying(false); return d; } return d + 1; }), reducedMotion() ? 600 : 140);
    return () => clearInterval(t);
  }, [playing, n]);
  useEffect(() => setSel(null), [cam, idx]);
  return (
    <Gate error={f.error} ready={!!f.data} what={`${idx} tiles`}>{() => {
      const d = f.data!; const s = d.cameras[cam]; const di = Math.min(day, n - 1);
      const med = s.median[di];
      const values = new Map<number, number | null>(s.tile_ids.map((id, i) => {
        const v = s.tiles[i][di];
        return [id, v == null ? null : view === "diff" ? (med == null ? null : v - med) : v];
      }));
      const x = days(d);
      const selI = sel == null ? -1 : s.tile_ids.indexOf(sel);
      return (
        <div className="grid g-side">
          <Frame title={`${idx} by tile, ${fmtDayLong(x[di])}`} subtitle={view === "diff" ? "Tile minus scene median on that day: where the canopy is ahead or behind" : "Tile value (7-day rolling median), relative to 15 Mar-15 Apr"}
            prov="result" source="indices_daily.csv (tile level)"
            toolbar={<>
              <Seg label="View" value={view} onChange={setView} options={[{ value: "diff", label: "Difference from scene" }, { value: "value", label: "Value" }]} />
            </>}
            table={{ rows: s.tile_ids.map((id, i) => ({ tile: id, day: d.days[di], value: s.tiles[i][di], scene_median: med })), file: `${idx}_${cam}_${d.days[di]}.csv` }}>
            <div className="player">
              <button className="icon-btn" onClick={() => { if (di >= n - 1) setDay(0); setPlaying((p) => !p); }} aria-label={playing ? "Pause" : "Play through the season"}>{playing ? <Icon.pause /> : <Icon.play />}</button>
              <input type="range" min={0} max={n - 1} value={di} onChange={(e) => { setPlaying(false); setDay(+e.target.value); }} aria-label="Day" style={{ flex: 1 }} />
              <span className="date">{fmtDay(x[di])}</span>
            </div>
            <TileMap tiles={tiles.tiles[cam].filter((t) => t.good)} values={values} background={`img/scene_${cam}.png`} kind={view === "diff" ? "div" : "seq"} palette={view === "diff" ? undefined : indexPalette(idx)}
              label={view === "diff" ? "Tile - scene median" : idx} selected={sel} onSelect={setSel} format={(v) => fmtNum(v)} />
          </Frame>
          <Frame title={sel == null ? "Select a tile" : `Tile ${sel} against the scene`} subtitle="7-day rolling median" prov="result" source="indices_daily.csv">
            {selI < 0 ? <div className="chart-empty" style={{ minHeight: 160 }}>Click a tile on the map to follow it through the season.</div> : (
              <>
                <LineChart x={x} height={260} presets={false} zero format={(v) => fmtNum(v)} rules={[{ date: x[di], label: fmtDay(x[di]) }]}
                  series={[{ id: "m", label: "Scene median", color: "var(--ink-3)", values: s.median, band: { lo: s.q25, hi: s.q75 }, dashed: true },
                    { id: "t", label: `Tile ${sel}`, color: camColor(cam), values: s.tiles[selI] }]} />
                <Legend items={[{ label: `Tile ${sel}`, color: camColor(cam) }, { label: "Scene median (IQR band)", color: "var(--ink-3)", dashed: true }]} />
              </>
            )}
          </Frame>
        </div>
      );
    }}</Gate>
  );
}

function FactorView({ idx, cam, tiles, ph }: { idx: string; cam: string; tiles: TilesFile; ph: Phen }) {
  const fc = useData<Record<string, Record<"raw" | "adj", Record<string, Curve>>>>("factor_curves.json");
  const [mode, setMode] = useState<"raw" | "adj">("adj");
  const [map, setMap] = useState<"loading" | "zone">("loading");
  return (
    <Gate error={fc.error} ready={!!fc.data} what="factor model">{() => {
      const c = fc.data![idx]?.[mode]?.[cam];
      if (!c) return <div className="chart-empty">No factor model for {idx}.</div>;
      const x = c.days.map(dateOf);
      const lo = c.level.map((v, i) => v - 1.96 * c.level_se[i]), hi = c.level.map((v, i) => v + 1.96 * c.level_se[i]);
      const rules: VRule[] = c.onset ? [{ date: dateOf(c.onset), label: `rise begins ${fmtDay(dateOf(c.onset))}`, color: "var(--ink-2)" }] : [];
      const summ = (mode === "raw" ? ph.factor_raw : ph.factor_adj).find((r) => r.index === idx && r.camera === cam);
      const zones = (mode === "raw" ? ph.zones_raw : ph.zones_adj).filter((z) => z.index === idx && z.camera === cam);
      const values = new Map<number, number | null>(zones.map((z) => [z.id, map === "loading" ? z.loading : z.zone]));
      const nZones = Math.max(0, ...zones.map((z) => z.zone));
      return (
        <div className="grid g2">
          <Frame title="Shared scene factor" subtitle="Smoothed level with 95 % band; dots = daily factor estimate" prov="result" source="advanced_ts.analyse on indices_daily(_adj).csv"
            toolbar={<Seg label="Input" value={mode} onChange={setMode} options={[{ value: "adj", label: "Sun-angle adjusted" }, { value: "raw", label: "Raw daily" }]} />}
            table={{ rows: c.days.map((d, i) => ({ day: d, factor: c.factor[i], level: c.level[i], level_lo95: lo[i], level_hi95: hi[i], slope: c.slope[i] })), file: `factor_${idx}_${cam}_${mode}.csv` }}>
            <LineChart x={x} height={270} zero rules={rules} format={(v) => fmtNum(v)}
              series={[{ id: "f", label: "Daily factor", color: "var(--ink-3)", values: c.factor, points: true, width: 0, muted: false },
                { id: "l", label: "Smoothed level", color: camColor(cam), values: c.level, band: { lo, hi }, bandLabel: "95 %" }]} />
            <Legend items={[{ label: "Smoothed level", color: camColor(cam) }, { label: "95 % band", color: camColor(cam), band: true }, { label: "Daily factor (dots)", color: "var(--ink-3)" }]} />
            <p className="small muted">'Rise begins' is the first day the smoothed slope's 95 % band is above zero. The shared curve mixes canopy change with light and atmosphere common to the whole scene.</p>
          </Frame>
          <Frame title={map === "loading" ? "How strongly each tile follows the shared curve" : `Spatial zones (${nZones})`}
            subtitle={map === "loading" ? "Loading: 1 = moves with the scene; higher = stronger seasonal response" : "Clusters of tiles with similar loading and residual pattern"}
            prov="result" source="tile_factor_zones_*.csv"
            toolbar={<Seg label="Map" value={map} onChange={setMap} options={[{ value: "loading", label: "Loading" }, { value: "zone", label: "Zones" }]} />}
            table={{ rows: zones as unknown as Record<string, unknown>[], file: `zones_${idx}_${cam}_${mode}.csv` }}>
            <TileMap tiles={tiles.tiles[cam].filter((t) => t.good)} values={values} background={`img/scene_${cam}.png`} kind={map === "loading" ? "seq" : "cat"}
              catColors={ZONE_COLORS} label={map === "loading" ? "Loading" : "Zone"} format={(v) => (map === "zone" ? `Zone ${v}` : fmtNum(v))} />
            {map === "zone" && <Legend items={Array.from({ length: nZones }, (_, i) => ({ label: `Zone ${i + 1}`, color: ZONE_COLORS[i + 1], box: true }))} />}
            {summ && (
              <dl className="kv small" style={{ marginTop: 10 }}>
                <dt>Spatial coherence</dt><dd>Moran's I = {summ.moran_I.toFixed(3)}, p = {summ.moran_p.toFixed(3)} {summ.moran_p <= 0.05 ? "(neighbouring tiles behave alike)" : "(not significant)"}</dd>
                <dt>Zones</dt><dd>{summ.zones} (silhouette {summ.silhouette.toFixed(2)})</dd>
                <dt>Tiles</dt><dd>{summ.tiles}</dd>
              </dl>
            )}
          </Frame>
        </div>
      );
    }}</Gate>
  );
}

function OnsetTable({ ph, idx }: { ph: Phen; idx: string }) {
  const rows = ALL.flatMap((k) => ["245", "246"].map((c) => {
    const cc = ph.camera_curve.find((r) => r.index === k && r.camera === c);
    const gp = ph.gp_adj.find((r) => r.index === k && r.camera === c);
    const fr = ph.factor_raw.find((r) => r.index === k && r.camera === c), fa = ph.factor_adj.find((r) => r.index === k && r.camera === c);
    return { index: k, camera: c, camera_curve: cc?.onset_date ?? null, gp: gp ? `${gp.onset_median} (${gp.onset_5pct} - ${gp.onset_95pct}), ${gp.draws_crossing} draws` : null,
      factor_raw: fr?.onset_date ?? null, factor_adj: fa?.onset_date ?? null, moran_p: fa?.moran_p ?? null };
  }));
  const f = (v: unknown) => (v == null ? "-" : String(v).replace(/2026-(\d\d)-(\d\d)/g, (_, m, d) => fmtDay(dateOf(`2026-${m}-${d}`))));
  const sorted = [...rows.filter((r) => r.index === idx), ...rows.filter((r) => r.index !== idx)];
  return (
    <Frame title="Onset dates by method" subtitle={`All 36 indices, ${idx} first; '-' = no estimate (the method found no onset or could not be fitted); * use with care, ! unreliable`} prov="result"
      source="tile_phenology*.csv, gp_onset_WI_WBI.csv, factor_summary_*.csv" table={{ rows, file: "onset_by_method.csv" }}>
      <DataTable flat max={80} initial={12} rows={sorted} columns={[
        { key: "index", label: "Index", fmt: (v) => `${v}${relOf(String(v)) === "unreliable" ? " !" : relOf(String(v)) === "care" ? " *" : ""}` }, { key: "camera", label: "Camera" },
        { key: "camera_curve", label: "Change point, scene curve", fmt: f }, { key: "gp", label: "Gaussian process (90 % interval)", fmt: f },
        { key: "factor_raw", label: "Factor rise, raw", fmt: f }, { key: "factor_adj", label: "Factor rise, adjusted", fmt: f },
        { key: "moran_p", label: "Moran p (adj.)", num: true, fmt: (v) => (v == null ? "-" : (v as number).toFixed(3)) }]} />
      <p className="small muted" style={{ padding: "8px 2px 0" }}>'none' = the factor model found no day on which the rise rate was credibly above zero. The methods answer different questions: the change point is where a flat baseline best turns into a linear rise (7-day smoothed scene median); the Gaussian process gives the date its posterior crosses a threshold; the factor model gives the first day its rise rate is credibly above zero, so earlier factor dates are expected.</p>
    </Frame>
  );
}

function TileOnset({ ph, tiles, cam }: { ph: Phen; tiles: TilesFile; cam: string }) {
  const avail = useMemo(() => Array.from(new Set(ph.tiles.map((t) => t.index))), [ph]);
  const [k, setK] = useState(avail.includes("WI_WBI") ? "WI_WBI" : avail[0] ?? "WI_WBI");
  const [metric, setMetric] = useState<"onset_doy" | "amplitude">("onset_doy");
  const rows = ph.tiles.filter((t) => t.index === k && t.camera === cam);
  const values = new Map<number, number | null>(rows.map((r) => [r.id, r[metric]]));
  return (
    <Frame title={metric === "onset_doy" ? `Onset date per tile, ${k}` : `Seasonal amplitude per tile, ${k}`} subtitle={`Camera ${cam}; change-point (flat, then linear rise) fit to each tile`} prov="result" source="tile_phenology.csv"
      toolbar={<>
        <Select label="Index" value={k} onChange={setK} options={indexOptions(ALL.filter((a) => avail.includes(a)))} />
        <Seg label="Measure" value={metric} onChange={setMetric} options={[{ value: "onset_doy", label: "Onset date" }, { value: "amplitude", label: "Amplitude" }]} />
      </>}
      table={{ rows: rows.map((r) => ({ ...r, onset_date: r.onset_doy == null ? null : fmtDay(dayOfYearToDate(r.onset_doy)) })), file: `tile_onset_${k}_${cam}.csv` }}>
      <TileMap tiles={tiles.tiles[cam].filter((t) => t.good)} values={values} background={`img/scene_${cam}.png`} kind="seq"
        label={metric === "onset_doy" ? "Onset" : "Amplitude"} format={(v) => (metric === "onset_doy" ? fmtDay(dayOfYearToDate(Math.round(v))) : fmtNum(v))} />
      <p className="small muted" style={{ marginTop: 8 }}>{rows.filter((r) => r.onset_doy == null).length} tiles without a fitted onset are drawn as outlines.</p>
    </Frame>
  );
}
