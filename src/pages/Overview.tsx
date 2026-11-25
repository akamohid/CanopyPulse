import { CamLabel, CountUp, Frame, Prov, SectionTitle, Status } from "../components/ui";
import { LineChart, Legend, type VRule } from "../charts/LineChart";
import { camColor, IndexFile, Overview, useData } from "../lib/data";
import { fmtDay, fmtDayLong } from "../lib/format";
import { dateOf, days, Gate, TRUSTED, useAll } from "./shared";
import * as d3 from "d3";
import { PROJECT } from "../lib/project";
import { useThemeVersion, cssVar } from "../lib/hooks";

interface Spec { wavelengths: number[]; cameras: Record<string, { monthly_shape: Record<string, (number | null)[]> }> }

/** Opening band: project title, plus the real mean May spectral shape of camera 245 as 25 bars. */
function Intro({ spec }: { spec?: Spec }) {
  useThemeVersion();
  const shape = spec?.cameras["245"]?.monthly_shape["2026-05"];
  const wl = spec?.wavelengths ?? [];
  const max = shape ? Math.max(...shape.map((v) => v ?? 0)) : 1;
  const red = cssVar("--div-neg") || "#9c5f22", leaf = cssVar("--accent") || "#2e7d4f", moss = cssVar("--moss") || "#7fae5a";
  const col = (w: number) => (w < 700 ? d3.interpolateLab(red, leaf)((w - 665) / 35) : d3.interpolateLab(leaf, moss)(Math.min(1, (w - 700) / 120)));
  return (
    <section className="intro" aria-label="Project">
      <div>
        <span className="eyebrow">CanopyPulse | final-year project</span>
        <h1 tabIndex={-1}>{PROJECT.title}</h1>
        <p className="lede">Two fixed 25-band cameras have been photographing the oak canopy at the BIFoR free-air CO₂ enrichment site every ten minutes or so since January 2026.
          This dashboard follows that data from the raw images to spectra, 36 vegetation indices, onset dates and forecasts. All figures use the full dataset unless a chart says otherwise.</p>
        <div className="intro-meta"><span className="pill">2 cameras</span><span className="pill">25 bands, 665-975 nm</span><span className="pill">1 Jan - 3 Jun 2026</span><span className="pill">36 indices</span></div>
      </div>
      {shape && (
        <figure className="ribbon" style={{ margin: 0 }}>
          <div className="ribbon-bars" role="img" aria-label="Mean May spectral shape of camera 245 across the 25 bands">
            {shape.map((v, i) => <i key={i} title={`${wl[i]} nm: ${(v ?? 0).toFixed(2)}`} style={{ height: `${((v ?? 0) / max) * 100}%`, ["--c" as string]: col(wl[i]), ["--i" as string]: i }} />)}
          </div>
          <div className="ribbon-axis"><span>{wl[0]} nm</span><span>red edge</span><span>near-infrared</span><span>{wl[wl.length - 1]} nm</span></div>
          <figcaption className="ribbon-cap">Mean canopy spectral shape in May, camera 245 (band / mean of all bands). Pipeline result.</figcaption>
        </figure>
      )}
    </section>
  );
}

interface GP { camera: string; index: string; onset_median: string; onset_5pct: string; onset_95pct: string; draws_crossing: string }
interface Run { key: string; label: string; median_lstm: number; median_ridge: number; lstm_beats_persistence: number; lstm_beats_ridge: number; indices: number; cases: number }

const STAGES: { n: string; m: string; title: string; text: string; state: "done" | "partial" | "blocked" }[] = [
  { n: "1", m: "M1", title: "Ingestion & QC", text: "Every file read and checked by content.", state: "done" },
  { n: "2", m: "M2", title: "Spectral extraction", text: "25-band cubes; shift-tracked 24 × 24 px canopy tiles.", state: "done" },
  { n: "3", m: "M3", title: "Index engine", text: "36 indices, relative to a spring baseline.", state: "done" },
  { n: "4", m: "M4", title: "Phenology & spatial", text: "Shared curve, tile differences, onset dates.", state: "done" },
  { n: "5", m: "M5", title: "Illumination", text: "Sun-angle response for all 36 indices.", state: "done" },
  { n: "6", m: "M6", title: "Forecasting", text: "Baselines, Gaussian process and LSTM.", state: "done" },
  { n: "7", m: "M9, M10", title: "Site data & drivers", text: "Weather and soil joined; sky noise removed.", state: "done" },
  { n: "8", m: "M11", title: "Multimodal models", text: "Ridge, LSTM and fusion with weather and soil.", state: "done" },
  { n: "9", m: "M12", title: "eCO₂ vs aCO₂", text: "Leaf traits and camera contrast; replicated test open.", state: "partial" },
  { n: "10", m: "M7, M8", title: "Publishing & dashboard", text: "JSON data contract and this site.", state: "done" },
  { n: "11", m: "", title: "Calibration", text: "Needs dark and white reference frames.", state: "blocked" },
];

const STATUS: { claim: string; detail: string; kind: "good" | "warn" | "bad"; label: string }[] = [
  { claim: "Processing, QC, tiles, spectra, indices", detail: "Run end to end on the full January-June dataset", kind: "good", label: "Done" },
  { claim: "Onset dates and spatial zones", detail: "Run on real data; the shared curve mixes canopy, sky and atmosphere", kind: "warn", label: "Done, limited" },
  { claim: "Sun-angle correction", detail: "Small within-day effect, but it enlarges the measured spring rise of greenness indices", kind: "warn", label: "Done, affects results" },
  { claim: "LSTM forecasting", detail: "All 36 indices, three input sets; small gain over a linear model on the trusted indices", kind: "warn", label: "Done, modest gain" },
  { claim: "Weather, soil and leaf-trait data", detail: "BIFoR records joined to the camera days; camera clocks verified as UTC", kind: "good", label: "Done" },
  { claim: "Elevated CO₂ vs control", detail: "Cameras face A6 (eCO₂) and A5 (aCO₂): one array each, so a description; leaf traits give the 3 against 3 test", kind: "warn", label: "Done, n = 1 per camera" },
  { claim: "Absolute reflectance", detail: "No calibration frames; values are relative trends", kind: "bad", label: "Not possible yet" },
];

export function OverviewPage() {
  const { data, error } = useAll<{ ov: Overview; wi: IndexFile; ph: { gp_adj: GP[] }; md: { runs: Run[]; rows?: [string, string, string, string, number, number, number][] }; spec: Spec }>({
    ov: "overview.json", wi: "indices/WI_WBI.json", ph: "phenology.json", md: "models.json", spec: "spectra.json",
  });
  return (
    <>
      <Intro spec={data?.spec} />
      <Gate error={error} ready={!!data} what="project summary">{() => {
        const { ov, wi, ph, md } = data!;
        const x = days(wi);
        const gp = ph.gp_adj.filter((g) => g.index === "WI_WBI");
        const inv = ov.inventory;
        const series = ["245", "246"].map((c) => ({ id: c, label: `Camera ${c}`, color: camColor(c), values: (wi.cameras[c].adj ?? wi.cameras[c]).median }));
        const rules: VRule[] = [
          ...gp.map((g) => ({ date: dateOf(g.onset_5pct), label: "", color: camColor(g.camera), span: [dateOf(g.onset_5pct), dateOf(g.onset_95pct)] as [Date, Date] })),
          ...gp.map((g) => ({ date: dateOf(g.onset_median), label: `${g.camera}: ${fmtDay(dateOf(g.onset_median))}`, color: camColor(g.camera) })),
        ];
        const dailyRows = (md.rows ?? []).filter((r) => r[0] === "daily");
        const medOf = (rows: typeof dailyRows) => rows.length ? { l: d3.median(rows, (r) => r[5]) ?? 0, r: d3.median(rows, (r) => r[6]) ?? 0 } : null;
        const tr = medOf(dailyRows.filter((r) => TRUSTED.includes(r[1]))), al = medOf(dailyRows);
        return (
          <>
            <div className="hero">
              <section className="card hero-finding" aria-label="Headline result">
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
                  <span className="eyebrow">Main result: water index (WI/WBI)</span><Prov kind="result" />
                </div>
                <div className="big">Early May<small>spring onset, both cameras</small></div>
                <p>A Gaussian-process fit to the sun-angle-adjusted water index puts the onset of the spring rise at
                  {gp.map((g, i) => <span key={g.camera}>{i ? " and " : " "}<b>{fmtDayLong(dateOf(g.onset_median))}</b> for camera {g.camera} (90 % interval {fmtDay(dateOf(g.onset_5pct))}-{fmtDay(dateOf(g.onset_95pct))})</span>)}.
                  The two intervals overlap almost completely.</p>
                <p className="small muted">This is not a CO₂ effect. We don't yet know which patch each camera or tile looks at, so treatment and control can't be compared.</p>
                <div className="kv small">
                  <dt>Index</dt><dd>WI/WBI = R897 / R962 (nearest bands to the literature R900 / R970), relative to 15 Mar-15 Apr</dd>
                  <dt>Draws crossing threshold</dt><dd>{gp.map((g) => `${g.camera}: ${g.draws_crossing}`).join(", ")}</dd>
                </div>
              </section>
              <Frame title="Water index, scene median" subtitle="Shaded: 90 % onset interval per camera" prov="result" source="indices_daily_adj.csv, gp_onset_WI_WBI.csv"
                table={{ rows: x.map((d, i) => ({ day: wi.days[i], cam245: series[0].values[i], cam246: series[1].values[i] })), file: "wi_wbi_scene_median.csv" }}>
                <LineChart x={x} series={series} rules={rules} height={270} presets={false} animate />
                <Legend items={series.map((s) => ({ label: s.label, color: s.color }))} />
              </Frame>
            </div>

            <div className="card stat-row six" style={{ marginTop: 18 }} aria-label="Dataset in numbers">
              <div className="stat"><span className="k">Image files read</span><span className="v"><CountUp to={inv.files_total} /></span><span className="s">{inv.files_unreadable} unreadable, excluded</span></div>
              <div className="stat"><span className="k">Usable frames</span><span className="v"><CountUp to={inv.usable_total} /></span><span className="s">{inv.usable_by_camera["245"].toLocaleString("en-GB")} + {inv.usable_by_camera["246"].toLocaleString("en-GB")} by camera</span></div>
              <div className="stat"><span className="k">Days with data</span><span className="v"><CountUp to={inv.days_with_data["245"]} /><small className="muted"> / {inv.calendar_days}</small></span><span className="s">3-4 January missing</span></div>
              <div className="stat"><span className="k">Canopy tiles kept</span><span className="v"><CountUp to={ov.tiles_good["245"] + ov.tiles_good["246"]} /></span><span className="s">of {ov.tiles_total["245"] + ov.tiles_total["246"]} after tile QC</span></div>
              <div className="stat"><span className="k">Tile spectra</span><span className="v"><CountUp to={ov.spectra_rows ?? 0} /></span><span className="s">tile x frame, 10:00-14:00 UTC</span></div>
              <div className="stat"><span className="k">Index columns</span><span className="v"><CountUp to={ov.indices.length} /></span><span className="s">{ov.indices.filter((i) => i.adjusted).length} with sun-angle adjustment</span></div>
            </div>

            <SectionTitle title="Where the analysis stands" sub="What is finished and what is still open" />
            <div className="grid g2">
              <section className="card" aria-label="Claim status">
                <div className="ledger">
                  {STATUS.map((s) => (
                    <div className="ledger-row" key={s.claim}>
                      <div><div>{s.claim}</div><div className="d">{s.detail}</div></div>
                      <Status kind={s.kind}>{s.label}</Status>
                    </div>
                  ))}
                </div>
              </section>
              <section className="card card-pad" aria-label="Key numbers">
                <h3 className="h3">Main findings so far</h3>
                <ol className="findings">
                  <li><b>Images were mixed 8- and 10-bit.</b> Files up to 10 March are 8-bit mosaics; all 8 sampled frames pass the pattern test and are scaled x4. <a href="#/data">Data &amp; quality</a></li>
                  <li><b>Sun angle hides part of the spring rise.</b> It explains only 0.2-2.6 % of within-day variation, but after adjusting for it the spring rise of most greenness and red-edge indices is roughly 30-60 % larger. The water index changes far less. <a href="#/illumination">Illumination</a></li>
                  {tr ? <li><b>Forecasting gains are modest.</b> On the 14 trusted indices the LSTM edges out a linear model (median skill {tr.l.toFixed(2)} vs {tr.r.toFixed(2)} on daily inputs); across all 36 the linear model does {al && al.r >= al.l ? "as well or better" : "slightly worse"} ({al?.l.toFixed(2)} vs {al?.r.toFixed(2)}). <a href="#/models">Forecasting</a></li>
                    : <li><b>No LSTM results in this build yet.</b> They appear once the LSTM stage has run. <a href="#/models">Forecasting</a></li>}
                </ol>
              </section>
            </div>

            <SiteBand />

            <SectionTitle title="Pipeline" sub="Raw files to results, with module IDs. Amber: in progress. Grey: blocked." />
            <section className="card" aria-label="Pipeline stages">
              <div className="flow">
                {STAGES.map((s) => (
                  <div className={`flow-step ${s.state}`} key={s.n}>
                    <span className="n">Stage {s.n}{s.m ? ` · ${s.m}` : ""}, {s.state === "done" ? "complete" : s.state === "partial" ? "in progress" : "blocked"}</span>
                    <h4>{s.title}</h4><p>{s.text}</p>
                  </div>
                ))}
              </div>
            </section>

            <SectionTitle title="Labels used on the charts" />
            <div className="grid g4 legend-cards">
              {(["result", "sample", "reference", "illustrative"] as const).map((k) => (
                <div className="card card-pad" key={k}><Prov kind={k} /><p className="small" style={{ marginTop: 8 }}>{{
                  result: "Computed by the pipeline from all 38,997 files (1 Jan-3 Jun 2026).",
                  sample: "A single raw frame from the dataset, shown as recorded. Used only in the frame viewer and as the tile-map background picture; no result is based on it.",
                  reference: "Transcribed from the project documents and literature tables.",
                  illustrative: "A schematic that explains an idea; it carries no data.",
                }[k]}</p></div>
              ))}
            </div>
            <p className="small muted" style={{ marginTop: 12 }}>
              Index values are relative to each tile's own 15 March-15 April level because no calibration frames exist yet: read trends, not absolute values.
              Cameras are drawn as <CamLabel c="245" /> and <CamLabel c="246" /> throughout.
            </p>
          </>
        );
      }}</Gate>
    </>
  );
}

interface WadjLite { summary: { index: string; r2_week_out: number; noise_reduction_pct: number }[] }
interface TraitsLite { effects: { trait: string; pct_of_b: number; years_lower: number; n_years: number; ci95: number }[] }
interface OnsetLite { transpiration?: { year: number; sensor: string; depth_m: number; rises: boolean; at_edge: boolean; onset_doy: number }[] }
interface StressLite { spells: { share_tiles_below: number; ci95: number; spell_start: string }[] }

/** Headline numbers from the BIFoR site data, each linking to its page. Cards appear only for files present in the build. */
function SiteBand() {
  const w = useData<WadjLite>("bifor_wadj.json"), t = useData<TraitsLite>("bifor_traits.json");
  const o = useData<OnsetLite>("bifor_onset.json"), st = useData<StressLite>("bifor_stress.json");
  const cards: { href: string; k: string; v: string; s: string }[] = [];
  if (w.data) {
    const r2 = w.data.summary.filter((r) => TRUSTED.includes(r.index)).map((r) => r.r2_week_out);
    if (r2.length) cards.push({ href: "#/weather-adjusted", k: "Index noise that is sky", v: `${Math.round(100 * d3.median(r2)!)}%`, s: "median held-out R2, trusted indices; removed in the adjusted tables" });
  }
  if (o.data?.transpiration) {
    const g = o.data.transpiration.filter((r) => r.year === 2026 && r.sensor === "WET150" && r.depth_m === 0.2 && r.rises && !r.at_edge);
    if (g.length) cards.push({ href: "#/weather?tab=water", k: "Trees start drawing water", v: `${fmtDay(new Date(Date.UTC(2026, 0, d3.min(g, (r) => r.onset_doy)!)))} to ${fmtDay(new Date(Date.UTC(2026, 0, d3.max(g, (r) => r.onset_doy)!)))}`, s: `soil drawdown onset, ${g.length} FACE arrays, 20 cm` });
  }
  if (st.data?.spells.length) {
    const n = st.data.spells.filter((r) => r.share_tiles_below >= 0.75 && r.ci95 < 0).length;
    cards.push({ href: "#/stress", k: "Dry spell from " + fmtDay(dateOf(st.data.spells[0].spell_start)), v: `${n} of ${st.data.spells.length}`, s: "index and camera pairs below trend in most tiles" });
  }
  if (t.data) {
    const e = t.data.effects.find((r) => r.trait.startsWith("oak SLA (m2"));
    if (e) cards.push({ href: "#/traits", k: "Oak SLA under eCO₂", v: `${e.pct_of_b > 0 ? "+" : ""}${e.pct_of_b.toFixed(1)}%`, s: `lower in ${e.years_lower} of ${e.n_years} years: thicker leaves (BIFoR ground truth)` });
  }
  if (!cards.length) return null;
  return (
    <>
      <SectionTitle title="Site data & ground truth" sub="BIFoR weather, soil and leaf measurements joined to the camera results" />
      <div className="card stat-row" aria-label="Site data in numbers">
        {cards.map((c) => (
          <a className="stat stat-link" href={c.href} key={c.href}><span className="k">{c.k}</span><span className="v">{c.v}</span><span className="s">{c.s}</span></a>
        ))}
      </div>
    </>
  );
}
