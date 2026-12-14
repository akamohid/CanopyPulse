// Pages built on the BIFoR site data (weather, soil, leaf traits) joined to the camera results.
// Every number shown is read from the bifor_*.json files written by pipeline/bifor_data.py and multimodal.py.
import * as d3 from "d3";
import { useMemo, useState } from "react";
import { CamLabel, DataTable, Frame, PageHead, SectionTitle, Seg, Select, Tabs, Takeaways } from "../components/ui";
import { LineChart, Legend, type LineSeries, type VRule } from "../charts/LineChart";
import { XYChart } from "../charts/XYChart";
import { BarChart } from "../charts/BarChart";
import { DotPlot } from "../charts/DotPlot";
import { Matrix } from "../charts/Matrix";
import { TileMap } from "../charts/TileMap";
import { IntervalPlot, type IntervalRow } from "../charts/IntervalPlot";
import { camColor, TilesFile, type Envelope } from "../lib/data";
import { useParam } from "../lib/hooks";
import { dayOfYearToDate, fmtDay, fmtDayLong, fmtNum, fmtPct, fmtSigned } from "../lib/format";
import { dateOf, Gate, indexOptions, REL_LABEL, relOf, TRUSTED, useAll } from "./shared";

// ---------------------------------------------------------------- shapes (mirror pipeline/bifor_data.py export_*)
type Num = number | null;
interface Site {
  days: string[]; weather: Record<string, Num[]>; gdd_by_year: Record<string, Num[]>;
  spring?: { year: number; T_mar_apr: number; rain_mar_apr: number; gdd5_30_april: number }[];
  clock?: { camera: string; days: number; median_offset_min: number; before_29_march_min: number; after_29_march_min: number; jump_min: number; verdict: string }[];
  clock_days?: Record<string, { days: string[]; offset_min: Num[] }>;
  ingest?: { weather_from: string; weather_to: string; soil_from: string; soil_to: string; par_label_offset_min: number };
  soil?: Record<string, Record<string, { vwc: Num[]; drawdown: Num[] }>>; treatment?: Record<string, string>;
}
interface WadjRow { camera: string; index: string; r2_in_sample: number; r2_week_out: number; day_to_day_noise_raw: number; day_to_day_noise_adj: number; noise_reduction_pct: number }
interface GpOnset { camera: string; index: string; onset_median: string; onset_5pct: string; onset_95pct: string; table: string }
interface Wadj { summary: WadjRow[]; series?: Record<string, { days: string[]; raw: Record<string, Num[]>; adj: Record<string, Num[]> }>; raw_source?: string; onsets?: GpOnset[] }
interface Thermal { source: string; onset: string; gdd5_at_onset: number; gdd5_lo: Num; gdd5_hi: Num; [k: string]: string | number | null }
interface Transp { year: number; array: string; treatment: string; sensor: string; depth_m: number; dry_days: number; onset: string; onset_5pct: string; onset_95pct: string; onset_doy: number; slope_per_day: number; rises: boolean; at_edge: boolean }
interface Onset { thermal?: Thermal[]; transpiration?: Transp[] }
interface Spell { camera: string; index: string; tiles: number; mean_anomaly: number; ci5: number; ci95: number; share_tiles_below: number; median_z: number; spell_start: string }
interface Stress { spells: Spell[]; tiles?: Record<string, { ids: number[]; anomaly: Num[]; z: Num[] }>; links_tested?: number; links?: { camera: string; index: string; driver: string; lag_days: number; rho: number; p: number; n: number; q_bh: number }[] }
interface Effect { trait: string; comparison: string; years: string; n_years: number; mean_a: number; mean_b: number; mean_difference: number; ci5: number; ci95: number; pct_of_b: number; years_lower: number; wilcoxon_p: Num }
interface Traits { effects: Effect[]; sla_by_year: { year: number; treatment: string; SLA_mean: number; SLA_sd: number }[]; lai_by_year: { year: number; treatment: string; mean: number }[]; lma_by_array?: { treatment: string; array: string; LMA_mean: number; LMA_sd: number }[]; fumigation_from: number }
interface ContrastRow { contrast: string; index: string; before_mean: number; before_sd: number; after_mean: number; effect: number; ci5: number; ci95: number; effect_in_before_sd: number; soil_vwc20_diff_before?: number; soil_vwc20_diff_after?: number }
interface Contrast { rows: ContrastRow[]; map: Record<string, string>; diff?: { days: string[]; values: Record<string, Num[]> }; source_table?: string }
interface MMResult { index: string; dropped_group: string; camera: string; cut: string; model: string; h: number; rmse: number; skill_vs_persistence: number }
interface MMGain { index: string; dropped_group: string; camera: string; cut: string; model: string; h: number; gain_vs_ridge_ar_tuned: number; ci5: number; ci95: number }
interface MMRun { results: MMResult[]; gain: MMGain[]; info?: { drivers: string[]; window: number; device: string; source: string } }
type MM = Record<string, MMRun>;

const TREAT_COLOR: Record<string, string> = { eCO2: "var(--eco2)", aCO2: "var(--aco2)", undist: "var(--undist)" };
const TREAT_LABEL: Record<string, string> = { eCO2: "Elevated CO2 (eCO2)", aCO2: "Ambient CO2 with towers (aCO2)", undist: "Undisturbed (no towers)" };
const ARRAY_DASH: Record<string, boolean> = { A1: false, A4: true, A6: false, A2: false, A3: true, A5: false };
const sk = (v: number) => fmtSigned(v, 2);
const pctPts = (v: number) => `${Math.round(v)}%`;
const doy = (s: string) => Math.round((Date.parse(s.slice(0, 10) + "T00:00:00Z") - Date.UTC(+s.slice(0, 4), 0, 1)) / 864e5) + 1;
const dateFromDoy = (v: number) => fmtDay(dayOfYearToDate(Math.round(v)));
const rolling = (a: Num[], w: number) => a.map((_, i) => {
  const s = a.slice(Math.max(0, i - (w >> 1)), i + (w >> 1) + 1).filter((v): v is number => v != null);
  return s.length >= Math.ceil(w / 2) ? d3.median(s) ?? null : null;
});
const mean = (xs: number[]) => (xs.length ? d3.mean(xs)! : NaN);
/** Day-time drawdown is only meaningful on dry days (rain refills the soil during the day). */
const dryOnly = (dd: Num[], rain: Num[]) => dd.map((v, i) => ((rain[i] ?? 0) < 0.2 ? v : null));
const fromDay = (days: string[], first: string) => Math.max(0, days.findIndex((d) => d >= first));

/** Small strip under the page head: where the numbers come from and when they were written. */
function SourceStrip({ envs }: { envs: (Envelope<unknown> | undefined)[] }) {
  const e = envs.filter(Boolean) as Envelope<unknown>[];
  if (!e.length) return null;
  const gen = e.map((x) => x.generated).filter(Boolean).sort().pop();
  return <p className="small muted source-strip">Built from BIFoR site data and the camera tables by <code>pipeline/bifor_data.py</code>{gen ? `, written ${gen.replace("T", " ")}` : ""}. Rerun <code>pipeline\canopy_bifor.ps1</code> to refresh.</p>;
}

// =================================================================== Weather, soil & water use
export function WeatherPage() {
  const { data, envs, error } = useAll<{ s: Site; o: Onset; w: Wadj }>({ s: "bifor_site.json", o: "bifor_onset.json", w: "bifor_wadj.json" });
  const [tab, setTab] = useParam("tab", "weather");
  return (
    <>
      <PageHead title="Weather, soil & water use" lede="BIFoR weather and soil probes in the six FACE arrays, 1 January to 3 June 2026, and when the trees began drawing water compared with the camera onset." />
      <SourceStrip envs={[envs.s, envs.o]} />
      <Gate error={error} ready={!!data} what="site data">{() => <WeatherBody s={data!.s} o={data!.o} w={data!.w} tab={tab} setTab={setTab} />}</Gate>
    </>
  );
}

const WEATHER_VARS: { key: string; label: string; unit: string; fmt: (v: number) => string }[] = [
  { key: "T_mean", label: "Air temperature", unit: "C, daily mean with min and max", fmt: (v) => `${v.toFixed(1)} C` },
  { key: "rain", label: "Rain", unit: "mm per day", fmt: (v) => `${v.toFixed(1)} mm` },
  { key: "VPD_max", label: "Vapour pressure deficit", unit: "kPa, daily maximum", fmt: (v) => `${v.toFixed(2)} kPa` },
  { key: "PAR_sum", label: "Light (PAR)", unit: "mol per m2 per day", fmt: (v) => v.toFixed(1) },
  { key: "clearness_win", label: "Sky clearness, 10-14 UTC", unit: "PAR / clear-sky PAR", fmt: (v) => v.toFixed(2) },
  { key: "vap_win", label: "Water vapour in the air, 10-14 UTC", unit: "kPa", fmt: (v) => `${v.toFixed(2)} kPa` },
  { key: "gdd5", label: "Accumulated warmth", unit: "degree days above 5 C since 1 Jan", fmt: (v) => v.toFixed(0) },
];

function WeatherBody({ s, o, w, tab, setTab }: { s: Site; o: Onset; w: Wadj; tab: string; setTab: (t: string) => void }) {
  const x = useMemo(() => s.days.map(dateOf), [s.days]);
  const [v, setV] = useState("T_mean");
  const [depth, setDepth] = useState("20cm");
  const [metric, setMetric] = useState<"vwc" | "drawdown">("vwc");
  const spring = s.spring ?? [];
  const y26 = spring.find((r) => r.year === 2026);
  const rankT = y26 ? [...spring].sort((a, b) => b.T_mar_apr - a.T_mar_apr).findIndex((r) => r.year === 2026) + 1 : null;
  const clockOk = (s.clock ?? []).every((c) => c.verdict.startsWith("UTC"));
  const wv = WEATHER_VARS.find((w) => w.key === v)!;
  const wSeries: LineSeries[] = [{
    id: v, label: wv.label, color: "var(--accent)", values: s.weather[v] ?? [], points: v === "rain",
    band: v === "T_mean" ? { lo: s.weather.T_min ?? [], hi: s.weather.T_max ?? [] } : undefined, bandLabel: "Daily min to max",
  }];
  const arrays = Object.keys(s.soil ?? {}).sort();
  const soilSeries: LineSeries[] = arrays.map((a) => ({
    id: a, label: `${a} (${s.treatment?.[a]})`, color: TREAT_COLOR[s.treatment?.[a] ?? ""] ?? "var(--ink-3)", dashed: ARRAY_DASH[a],
    values: metric === "vwc" ? s.soil![a][depth]?.vwc ?? [] : rolling(dryOnly(s.soil![a][depth]?.drawdown ?? [], s.weather.rain ?? []), 7),
  }));
  const years = Object.keys(s.gdd_by_year).sort();
  const maxLen = d3.max(years, (y) => s.gdd_by_year[y].length) ?? 0;
  const PAST = ["#c9d2c4", "#adb9a7", "#91a08b", "#75876f", "#5a6d54", "#425240"];
  const yearColors = years.map((_, i) => PAST[i % PAST.length]);
  return (
    <>
      {tab !== "water" && <Takeaways items={[
        { label: "Camera clocks", value: clockOk ? "UTC, checked" : "Check needed", tone: clockOk ? "good" : "warn",
          note: (s.clock ?? []).map((c) => `Camera ${c.camera}: ${fmtSigned(c.median_offset_min, 1)} min from solar noon, ${fmtSigned(c.jump_min, 1)} min change after 29 March`).join("; ") + "." },
        { label: "Spring 2026, March to April", value: y26 ? `${y26.T_mar_apr.toFixed(1)} C` : "-",
          note: y26 && rankT ? `Mean air temperature; number ${rankT} of ${spring.length} years since ${spring[0].year}. Warmth by 30 April: ${y26.gdd5_30_april.toFixed(0)} degree days.` : undefined },
        { label: "Records", value: s.ingest ? `${s.ingest.weather_from.slice(0, 4)} to ${s.ingest.weather_to.slice(0, 4)}` : "-",
          note: s.ingest ? `Weather every 30 min to ${fmtDayLong(dateOf(s.ingest.weather_to.slice(0, 10)))}; soil to ${fmtDayLong(dateOf(s.ingest.soil_to))}. Time labels sit ${Math.abs(s.ingest.par_label_offset_min).toFixed(1)} min from interval middles.` : undefined },
      ]} />}
      <Tabs label="Site data views" value={tab} onChange={setTab} tabs={[
        { id: "weather", label: "Weather" }, { id: "soil", label: "Soil moisture" }, { id: "warmth", label: "Warmth by year" }, { id: "clock", label: "Clock check" }, { id: "water", label: "Water use & onset" },
      ]} />
      <div className="tabpanel" key={tab}>
        {tab === "water" && <WaterBody o={o} s={s} w={w} />}
        {tab === "weather" && (
          <Frame title={wv.label} subtitle={wv.unit} prov="result" source="drivers_daily.csv (BIFoR FACE_weather_30min)"
            toolbar={<Select label="Variable" value={v} onChange={setV} options={WEATHER_VARS.map((w) => ({ value: w.key, label: w.label }))} />}
            table={{ rows: s.days.map((d, i) => ({ day: d, value: s.weather[v]?.[i] ?? null })), file: `weather_${v}.csv` }}>
            <LineChart x={x} series={wSeries} height={300} format={wv.fmt} zero={v === "rain" || v === "gdd5"} />
          </Frame>
        )}
        {tab === "soil" && (!arrays.length ? <div className="callout warn">This build was made with <code>--weather-only</code>, so the soil probes are not shown.</div> : (
          <Frame title={metric === "vwc" ? "Soil moisture by array" : "Day-time soil drawdown by array (7-day median)"} prov="result" source="soil_daily.csv (BIFoR FACE_soil_30min_long, WET150)"
            subtitle={metric === "vwc" ? "Volumetric water content (%), mean of the two probe locations per array" : "Moisture at 06 UTC minus 18 UTC on dry days: it grows once leaves are out and trees pull water from the soil during the day"}
            toolbar={<div className="filters" style={{ margin: 0 }}>
              <Seg label="Depth" value={depth} onChange={setDepth} options={["20cm", "50cm", "100cm"].map((d) => ({ value: d, label: d.replace("cm", " cm") }))} />
              <Seg label="Show" value={metric} onChange={setMetric} options={[{ value: "vwc", label: "Moisture" }, { value: "drawdown", label: "Drawdown" }]} />
            </div>}
            table={{ rows: s.days.map((d, i) => ({ day: d, ...Object.fromEntries(arrays.map((a) => [a, soilSeries.find((z) => z.id === a)?.values[i] ?? null])) })), file: `soil_${metric}_${depth}.csv` }}>
            <LineChart x={x} series={soilSeries} height={320} format={(q) => (metric === "vwc" ? `${q.toFixed(1)}%` : q.toFixed(2))} />
            <Legend items={soilSeries.map((z) => ({ label: z.label, color: z.color, dashed: z.dashed }))} />
          </Frame>
        ))}
        {tab === "warmth" && (
          <div className="grid g2">
            <Frame title="Accumulated warmth, 2021 to 2026" subtitle="Degree days above 5 C counted from 1 January; 2026 in green" prov="result" source="drivers_daily.csv">
              <XYChart x={d3.range(1, maxLen + 1)} xLabel="Day of year" xFormat={dateFromDoy} format={(q) => q.toFixed(0)}
                series={years.map((y, i) => ({ id: y, label: y, color: y === "2026" ? "var(--accent)" : yearColors[i], values: s.gdd_by_year[y], muted: y !== "2026" }))} />
              <Legend items={years.map((y, i) => ({ label: y, color: y === "2026" ? "var(--accent)" : yearColors[i] }))} />
            </Frame>
            <Frame title="Spring by year" subtitle="March and April" prov="result" source="spring_by_year.csv">
              <DataTable rows={spring as unknown as Record<string, unknown>[]} columns={[
                { key: "year", label: "Year" }, { key: "T_mar_apr", label: "Mean temp (C)", num: true, fmt: (q) => (q as number).toFixed(2) },
                { key: "rain_mar_apr", label: "Rain (mm)", num: true, fmt: (q) => (q as number).toFixed(0) }, { key: "gdd5_30_april", label: "Warmth by 30 Apr", num: true, fmt: (q) => (q as number).toFixed(0) }]} />
            </Frame>
          </div>
        )}
        {tab === "clock" && (
          <div className="grid g2">
            <Frame title="Middle of the camera's day against solar noon" subtitle="Halfway between first and last light, in minutes from solar noon (UTC). A camera on UK local time would jump by 60 min on 29 March." prov="result" source="clock_check_days.csv">
              {s.clock_days && (() => {
                const cams = Object.keys(s.clock_days);
                const all = Array.from(new Set(cams.flatMap((c) => s.clock_days![c].days))).sort();
                const xs = all.map(dateOf);
                return (<>
                  <LineChart x={xs} height={260} zero format={(q) => `${q.toFixed(0)} min`} rules={[{ date: dateOf("2026-03-29"), label: "UK clocks change" }]}
                    series={cams.map((c) => { const m = new Map(s.clock_days![c].days.map((d, i) => [d, s.clock_days![c].offset_min[i]])); return { id: c, label: `Camera ${c}`, color: camColor(c), points: true, values: all.map((d) => m.get(d) ?? null) }; })} />
                  <Legend items={cams.map((c) => ({ label: `Camera ${c}`, color: camColor(c) }))} />
                </>);
              })()}
            </Frame>
            <Frame title="Verdict" prov="result" source="clock_check.csv">
              <DataTable rows={(s.clock ?? []) as unknown as Record<string, unknown>[]} columns={[
                { key: "camera", label: "Camera" }, { key: "days", label: "Days", num: true }, { key: "median_offset_min", label: "Median offset (min)", num: true },
                { key: "jump_min", label: "Change after 29 Mar (min)", num: true }, { key: "verdict", label: "Verdict" }]} />
              <p className="small muted" style={{ marginTop: 10 }}>This closes one of the pipeline's assumptions: image times are UTC, so they line up with the BIFoR weather records without any shift.</p>
            </Frame>
          </div>
        )}
      </div>
    </>
  );
}

// =================================================================== Water use & onset (a tab of the weather page)
function WaterBody({ o, s, w }: { o: Onset; s: Site; w: Wadj }) {
  const [year, setYear] = useState("2026");
  const [depth, setDepth] = useState("0.2");
  const tr = (o.transpiration ?? []).filter((r) => String(r.year) === year && String(r.depth_m) === depth && r.sensor === "WET150" && r.rises);
  const good = tr.filter((r) => !r.at_edge);
  const byT = (t: string) => d3.median(good.filter((r) => r.treatment === t), (r) => r.onset_doy);
  const cam = (w.onsets ?? []).filter((r) => r.index === "WI_WBI");
  const rows: IntervalRow[] = [
    ...["eCO2", "aCO2"].flatMap((t) => tr.filter((r) => r.treatment === t).sort((a, b) => a.array.localeCompare(b.array)).map((r) => ({
      id: `${r.array}`, label: `${r.array}${r.at_edge ? " (edge)" : ""}`, mid: r.onset_doy, lo: doy(r.onset_5pct), hi: doy(r.onset_95pct), color: TREAT_COLOR[t],
      group: `Soil water uptake, ${TREAT_LABEL[t]}`, hollow: r.at_edge, tip: <div className="t-row"><span>Dry days used</span><b>{r.dry_days}</b></div>,
    }))),
    ...(year === "2026" ? cam.map((r) => ({
      id: `${r.camera}-${r.table}`, label: `Cam ${r.camera}, ${r.table === "weather-adjusted" ? "adjusted" : "raw"}`, mid: doy(r.onset_median), lo: doy(r.onset_5pct), hi: doy(r.onset_95pct),
      color: camColor(r.camera), group: "Camera onset, WI_WBI (Gaussian process)", hollow: r.table !== "weather-adjusted",
    })) : []),
  ];
  const th = o.thermal ?? [];
  const yrs = th.length ? Object.keys(th[0]).filter((k) => k.startsWith("same_warmth_")).map((k) => k.replace("same_warmth_", "")) : [];
  const i0 = fromDay(s.days, "2026-03-01"), i1 = s.days.findIndex((d) => d > "2026-06-12");
  const cut = <T,>(a: T[]) => a.slice(i0, i1 < 0 ? undefined : i1);
  const x = cut(s.days).map(dateOf);
  const arrays = Object.keys(s.soil ?? {}).sort();
  const dd: LineSeries[] = arrays.map((a) => ({ id: a, label: `${a} (${s.treatment?.[a]})`, color: TREAT_COLOR[s.treatment?.[a] ?? ""], dashed: ARRAY_DASH[a], values: cut(rolling(dryOnly(s.soil![a]["20cm"]?.drawdown ?? [], s.weather.rain ?? []), 7)) }));
  const rules: VRule[] = cam.filter((r) => r.table === "weather-adjusted").map((r) => ({ date: dateOf(r.onset_median), label: `Cam ${r.camera} onset`, color: camColor(r.camera) }));
  return (
    <>
      <Takeaways items={[
        { label: "Trees start drawing soil water (20 cm, 2026)", value: good.length ? `${dateFromDoy(d3.min(good, (r) => r.onset_doy)!)} to ${dateFromDoy(d3.max(good, (r) => r.onset_doy)!)}` : "-",
          note: byT("eCO2") != null && byT("aCO2") != null ? `Median ${dateFromDoy(byT("eCO2")!)} in eCO2 arrays and ${dateFromDoy(byT("aCO2")!)} in aCO2 arrays (${good.length} arrays).` : undefined },
        { label: "Camera onset (WI_WBI, weather-adjusted)", value: cam.filter((r) => r.table === "weather-adjusted").map((r) => fmtDay(dateOf(r.onset_median))).join(" / ") || "-",
          note: "Cameras 245 / 246. Both fall inside the soil range, so the spectral change and the start of water use agree." },
        { label: "Warmth at the camera onsets", value: th.filter((r) => r.source.startsWith("GP weather")).map((r) => r.gdd5_at_onset.toFixed(0)).join(" / ") || "-",
          note: "Degree days above 5 C since 1 January. The hindcast table shows when other years reached the same warmth." },
      ]} />
      <div className="grid g2">
        <Frame title="Onset dates with 90% intervals" subtitle="Soil: start of the rise in day-time drawdown (hinge model). Hollow soil points hit the edge of the 1 April to 31 May search window and are not trusted. Hollow camera points are before weather adjustment."
          prov="result" source="transpiration_onset.csv, gp_onset_*.csv"
          toolbar={<div className="filters" style={{ margin: 0 }}>
            <Seg label="Year" value={year} onChange={setYear} options={["2025", "2026"].map((y) => ({ value: y, label: y }))} />
            <Seg label="Probe depth" value={depth} onChange={setDepth} options={[{ value: "0.2", label: "20 cm" }, { value: "0.5", label: "50 cm" }, { value: "1", label: "100 cm" }]} />
          </div>}
          table={{ rows: tr as unknown as Record<string, unknown>[], file: `water_onset_${year}_${depth}.csv` }}>
          {rows.length ? <IntervalPlot rows={rows} label="Onset dates" format={dateFromDoy} /> : <div className="chart-empty" style={{ minHeight: 140 }}>No probes at this depth rise clearly in {year}.</div>}
          <Legend items={[{ label: "eCO2 array", color: TREAT_COLOR.eCO2 }, { label: "aCO2 array", color: TREAT_COLOR.aCO2 }, { label: "Camera 245 (A5)", color: camColor("245") }, { label: "Camera 246 (A6)", color: camColor("246") }]} />
        </Frame>
        <Frame title="Day-time soil drawdown at 20 cm" subtitle="Moisture lost between 06 and 18 UTC on dry days, 7-day rolling median per array, 1 March to 12 June; vertical lines mark the camera onsets" prov="result" source="soil_daily.csv">
          {arrays.length ? <><LineChart x={x} series={dd} height={300} rules={rules} format={(q) => q.toFixed(2)} /><Legend items={dd.map((z) => ({ label: z.label, color: z.color, dashed: z.dashed }))} /></> : <div className="chart-empty">Soil data not in this build.</div>}
        </Frame>
      </div>
      <SectionTitle title="Same warmth, other years" sub="The date each year reached the warmth at which each 2026 onset happened. These are model estimates for past years, not observations." />
      <Frame title="Thermal-time hindcast" prov="result" source="thermal_time.csv"
        table={{ rows: th as unknown as Record<string, unknown>[], file: "thermal_time.csv" }}>
        <DataTable rows={th.map((r) => ({ source: r.source, onset: fmtDay(dateOf(r.onset)), gdd: r.gdd5_at_onset, ...Object.fromEntries(yrs.map((y) => [y, r[`same_warmth_${y}`] ? fmtDay(dateOf(String(r[`same_warmth_${y}`]))) : "-"])) }))}
          columns={[{ key: "source", label: "Onset" }, { key: "onset", label: "Date" }, { key: "gdd", label: "Degree days", num: true, fmt: (q) => (q as number).toFixed(0) }, ...yrs.map((y) => ({ key: y, label: y }))]} />
      </Frame>
    </>
  );
}

// =================================================================== Dry-spell stress
export function StressPage() {
  const { data, envs, error } = useAll<{ st: Stress; s: Site; t: TilesFile }>({ st: "bifor_stress.json", s: "bifor_site.json", t: "tiles.json" });
  return (
    <>
      <PageHead title="Dry-spell stress" lede="Late May 2026 was warm and dry and the soil dried on every array. Did the canopy show it, and where? Each tile is compared with its own trend from the two weeks before the spell." />
      <SourceStrip envs={[envs.st]} />
      <Gate error={error} ready={!!data} what="stress results">{() => <StressBody st={data!.st} s={data!.s} tiles={data!.t} />}</Gate>
    </>
  );
}

function StressBody({ st, s, tiles }: { st: Stress; s: Site; tiles: TilesFile }) {
  const idxs = Array.from(new Set(st.spells.map((r) => r.index)));
  const [idx, setIdx] = useParam("index", idxs.includes("NDRE") ? "NDRE" : idxs[0]);
  const [cam, setCam] = useState<"245" | "246">("246");
  const [view, setView] = useState<"anomaly" | "z">("z");
  const sp = st.spells.find((r) => r.camera === cam && r.index === idx);
  const start = st.spells[0]?.spell_start;
  const tm = st.tiles?.[`${cam}|${idx}`];
  const values = useMemo(() => new Map(tm ? tm.ids.map((id, i) => [id, (view === "z" ? tm.z : tm.anomaly)[i]]) : []), [tm, view]);
  const j0 = fromDay(s.days, "2026-03-01"), j1 = s.days.findIndex((d) => d > "2026-06-12");
  const win = <T,>(a: T[]) => a.slice(j0, j1 < 0 ? undefined : j1);
  const x = win(s.days).map(dateOf);
  const spellRule: VRule[] = start ? [{ date: dateOf(start), label: "Dry spell", color: "var(--bad)", span: [dateOf(start), dateOf("2026-06-03")] }] : [];
  const arrays = Object.keys(s.soil ?? {});
  const soilMean = win(s.days.map((_, i) => d3.mean(arrays, (a) => s.soil![a]["20cm"]?.vwc[i] ?? undefined) ?? null));
  const order = TRUSTED.filter((k) => idxs.includes(k));
  const share = (c: string, k: string) => { const r = st.spells.find((q) => q.camera === c && q.index === k); return r ? 100 * r.share_tiles_below : null; };
  const strong = st.spells.filter((r) => r.share_tiles_below >= 0.75 && r.ci95 < 0);
  const sig = (st.links ?? []).filter((l) => l.q_bh < 0.05);
  return (
    <>
      <Takeaways items={[
        { label: "Dry spell", value: start ? `${fmtDay(dateOf(start))} to 3 Jun` : "none found", note: "Site soil moisture at 20 cm fell by 2 points or more in 7 days with under 5 mm of rain, after leaf-out." },
        { label: "Index and camera pairs below trend", value: `${strong.length} of ${st.spells.length}`, tone: strong.length ? "warn" : undefined,
          note: "At least 75% of tiles below their pre-spell trend, with the camera mean interval below zero. Read as exploratory: leaves were still maturing." },
        { label: "Day-to-day links to weather and soil", value: `${sig.length} of ${st.links_tested ?? 0}`,
          note: "Lagged correlations that survive the false-discovery correction (q below 0.05)." },
      ]} />
      <div className="filters">
        <Select label="Index" value={idx} onChange={setIdx} options={indexOptions(order)} />
        <Seg label="Camera" value={cam} onChange={(c) => setCam(c as "245" | "246")} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
        <Seg label="Colour by" value={view} onChange={(q) => setView(q as "anomaly" | "z")} options={[{ value: "z", label: "Standardised" }, { value: "anomaly", label: "Index units" }]} />
      </div>
      <div className="grid g2">
        <Frame title={`Stress map: ${idx}, camera ${cam}`} subtitle="Brown: below the pre-spell trend during the spell. Green: above it. Standardised = divided by each tile's own day-to-day scatter."
          prov="result" source="stress_tiles.csv"
          table={tm ? { rows: tm.ids.map((id, i) => ({ tile: id, anomaly: tm.anomaly[i], z: tm.z[i] })), file: `stress_${cam}_${idx}.csv` } : undefined}>
          {tm ? <TileMap tiles={tiles.tiles[cam].filter((t) => t.good)} values={values} background={`img/scene_${cam}.png`} kind="div" label={view === "z" ? "Standardised anomaly" : "Anomaly"} format={(q) => (view === "z" ? q.toFixed(2) : fmtNum(q))} />
            : <div className="chart-empty">No tile results for this pair.</div>}
          {sp && <dl className="kv small" style={{ marginTop: 10 }}>
            <dt>Tiles below trend</dt><dd>{fmtPct(sp.share_tiles_below)} of {sp.tiles}</dd>
            <dt>Camera mean change</dt><dd>{fmtSigned(sp.mean_anomaly, 4)} (90% interval {fmtSigned(sp.ci5, 4)} to {fmtSigned(sp.ci95, 4)})</dd>
            <dt>Median standardised change</dt><dd>{fmtSigned(sp.median_z, 2)}</dd>
          </dl>}
        </Frame>
        <Frame title="Share of tiles below trend during the spell" subtitle="Per trusted index; 50% is what noise alone would give" prov="result" source="stress_spells.csv"
          table={{ rows: st.spells as unknown as Record<string, unknown>[], file: "stress_spells.csv" }}>
          <DotPlot label="Share of tiles below trend" domain={[0, 100]} refValue={50} refLabel="chance" format={pctPts} groupOf={(k) => REL_LABEL[relOf(k)]}
            measures={[{ key: "245", label: "Camera 245 (A5)", color: camColor("245") }, { key: "246", label: "Camera 246 (A6)", color: camColor("246"), shape: "square" }]}
            rows={order.map((k) => ({ id: k, label: k, values: { "245": share("245", k), "246": share("246", k) } }))} />
          <Legend items={[{ label: "Camera 245 (circle)", color: camColor("245") }, { label: "Camera 246 (square)", color: camColor("246") }]} />
        </Frame>
      </div>
      <div style={{ marginTop: 20 }}>
        <Frame title="What the soil and air were doing" subtitle="Site soil moisture at 20 cm (mean of A1 to A6) and the day's highest vapour pressure deficit; shaded: the dry spell" prov="result" source="bifor_site.json">
          <div className="grid g2">
            <LineChart x={x} height={220} rules={spellRule} presets={false} format={(q) => `${q.toFixed(1)}%`} series={[{ id: "soil", label: "Soil moisture, 20 cm", color: "var(--aco2)", values: soilMean }]} />
            <LineChart x={x} height={220} rules={spellRule} presets={false} format={(q) => `${q.toFixed(2)} kPa`} series={[{ id: "vpd", label: "VPD max", color: "var(--bad)", values: win(s.weather.VPD_max ?? []) }]} />
          </div>
          <p className="small muted" style={{ marginTop: 6 }}>Camera images end on 3 June 2026; the soil record runs to 12 June.</p>
        </Frame>
      </div>
      <div style={{ marginTop: 20 }}>
        <Frame title="Strongest day-to-day links" subtitle="Change in the camera-median index against the driver some days earlier (Spearman). Sorted by corrected q value." prov="result" source="stress_links.csv">
          <DataTable rows={(st.links ?? []).slice(0, 25) as unknown as Record<string, unknown>[]} columns={[
            { key: "camera", label: "Camera" }, { key: "index", label: "Index" }, { key: "driver", label: "Driver" }, { key: "lag_days", label: "Lag (days)", num: true },
            { key: "rho", label: "rho", num: true, fmt: (q) => fmtSigned(q as number, 2) }, { key: "q_bh", label: "q", num: true, fmt: (q) => (q as number).toFixed(3) }, { key: "n", label: "n", num: true }]} />
        </Frame>
      </div>
    </>
  );
}

// =================================================================== eCO2 vs aCO2: leaf traits (ground truth) and camera contrast
export function TraitsPage() {
  const { data, envs, error } = useAll<{ g: Traits; c: Contrast }>({ g: "bifor_traits.json", c: "bifor_contrast.json" });
  const [view, setView] = useParam("view", "traits");
  return (
    <>
      <PageHead title="eCO2 vs aCO2" lede="Two views of the CO2 treatment: BIFoR's leaf measurements across the arrays (ground truth), and the image-based difference between camera 246 (A6, eCO2) and camera 245 (A5, aCO2)." />
      <SourceStrip envs={[envs.g, envs.c]} />
      <Tabs label="Treatment views" value={view} onChange={setView} tabs={[
        { id: "traits", label: "Leaf traits", hint: "BIFoR ground truth" }, { id: "contrast", label: "Camera contrast", hint: "from the images" },
      ]} />
      <div className="tabpanel" key={view}>
        <Gate error={error} ready={!!data} what="treatment data">{() => view === "contrast" ? <ContrastBody c={data!.c} /> : <TraitsBody g={data!.g} />}</Gate>
      </div>
    </>
  );
}

function TraitsBody({ g }: { g: Traits }) {
  const sla = g.effects.find((e) => e.trait.startsWith("oak SLA (m2"));
  const lai = g.effects.find((e) => e.trait.startsWith("oak LAI"));
  const inf = g.effects.find((e) => e.comparison.startsWith("undist"));
  const yrs = Array.from(new Set(g.sla_by_year.map((r) => r.year))).sort();
  const ser = (rows: { year: number; treatment: string }[], key: string, yrsX: number[]) => ["eCO2", "aCO2", "undist"].map((t) => {
    const m = new Map(rows.filter((r) => r.treatment === t).map((r) => [r.year, (r as unknown as Record<string, number>)[key]]));
    return { id: t, label: TREAT_LABEL[t], color: TREAT_COLOR[t], points: true, dashed: t === "undist", values: yrsX.map((y) => m.get(y) ?? null) };
  });
  const laiYrs = Array.from(new Set(g.lai_by_year.map((r) => r.year))).sort();
  const lmaRows: IntervalRow[] = (g.lma_by_array ?? []).map((r) => ({
    id: r.array, label: r.array, mid: r.LMA_mean, lo: r.LMA_mean - r.LMA_sd, hi: r.LMA_mean + r.LMA_sd, color: TREAT_COLOR[r.treatment] ?? "var(--ink-3)", group: TREAT_LABEL[r.treatment] ?? r.treatment,
  }));
  const effRows: IntervalRow[] = g.effects.map((e) => ({ id: e.trait, label: e.trait.replace(/ \(.*$/, "").replace("oak ", "Oak "), mid: e.mean_difference, lo: e.ci5, hi: e.ci95, color: e.ci95 < 0 || e.ci5 > 0 ? "var(--eco2)" : "var(--ink-3)", group: e.comparison,
    tip: <><div className="t-row"><span>Relative</span><b>{fmtSigned(e.pct_of_b, 1)}%</b></div><div className="t-row"><span>Years lower</span><b>{e.years_lower} of {e.n_years}</b></div></> }));
  return (
    <>
      <Takeaways items={[
        { label: "Oak SLA under eCO2", value: sla ? `${fmtSigned(sla.pct_of_b, 1)}%` : "-", tone: sla && sla.ci95 < 0 ? "good" : undefined,
          note: sla ? `${sla.mean_a.toFixed(1)} against ${sla.mean_b.toFixed(1)} m2/kg; lower in ${sla.years_lower} of ${sla.n_years} years (${sla.years}); 90% interval ${fmtSigned(sla.ci5, 2)} to ${fmtSigned(sla.ci95, 2)}. Thicker, denser leaves.` : undefined },
        { label: "Oak leaf area (LAI)", value: lai ? `${fmtSigned(lai.pct_of_b, 1)}%` : "-",
          note: lai ? `Interval ${fmtSigned(lai.ci5, 2)} to ${fmtSigned(lai.ci95, 2)}: no clear difference (${lai.years}).` : undefined },
        { label: "Towers alone", value: inf ? `${fmtSigned(inf.pct_of_b, 1)}%` : "-",
          note: inf ? `Undisturbed against aCO2 SLA, interval ${fmtSigned(inf.ci5, 2)} to ${fmtSigned(inf.ci95, 2)}: the infrastructure does not explain the eCO2 effect.` : undefined },
      ]} />
      <div className="grid g2">
        <Frame title="Oak specific leaf area by year" subtitle={`Leaf area per unit dry mass (m2/kg), July and August. CO2 enrichment from ${g.fumigation_from}.`} prov="reference" source="BIFoR SLA_LMA (SLA_summary_treat_by_year)"
          table={{ rows: g.sla_by_year as unknown as Record<string, unknown>[], file: "sla_oak_by_year.csv" }}>
          <XYChart x={yrs} series={ser(g.sla_by_year, "SLA_mean", yrs)} height={290} xLabel="Year" xFormat={(q) => String(Math.round(q))} format={(q) => q.toFixed(1)} xMarks={[{ x: g.fumigation_from, label: "eCO2 starts" }]} />
          <Legend items={["eCO2", "aCO2", "undist"].map((t) => ({ label: TREAT_LABEL[t], color: TREAT_COLOR[t], dashed: t === "undist" }))} />
        </Frame>
        <Frame title="Effects, paired by year" subtitle="Treatment minus comparison, mean over years with a bootstrap 90% interval; coloured when the interval excludes zero" prov="result" source="traits_effects.csv"
          table={{ rows: g.effects as unknown as Record<string, unknown>[], file: "traits_effects.csv" }}>
          <IntervalPlot rows={effRows} refValue={0} refLabel="no difference" label="Trait effects" format={(q) => fmtSigned(q, 2)} />
        </Frame>
        <Frame title="Oak leaf mass per area by array" subtitle="g/m2, all years pooled; mean plus and minus one standard deviation" prov="reference" source="BIFoR SLA_LMA (LMA_summary_array_all_years)">
          <IntervalPlot rows={lmaRows} label="LMA by array" format={(q) => q.toFixed(0)} />
        </Frame>
        <Frame title="Oak leaf area index from litter" subtitle="m2/m2 by year and treatment" prov="reference" source="BIFoR LAI (LAI_LL_summary_by_year_treatment)"
          table={{ rows: g.lai_by_year as unknown as Record<string, unknown>[], file: "lai_oak_by_year.csv" }}>
          <XYChart x={laiYrs} series={ser(g.lai_by_year, "mean", laiYrs)} height={260} xLabel="Year" xFormat={(q) => String(Math.round(q))} format={(q) => q.toFixed(2)} xMarks={[{ x: g.fumigation_from, label: "eCO2 starts" }]} />
        </Frame>
      </div>
      <div className="callout" style={{ marginTop: 20 }}>
        <b>Why this matters for the cameras.</b> Thicker leaves (higher LMA) hold more water and dry matter per unit area, which changes near-infrared and water-band reflectance. Camera 246 looks at A6 (eCO2) and camera 245 at A5 (aCO2), so the <a href="#/traits?view=contrast">camera contrast</a> tab asks whether the two views drift apart after leaf-out in the same direction. With one array per camera that is a description, not a test; the treatment test is the 3 against 3 arrays here.
      </div>
    </>
  );
}

// =================================================================== Camera contrast (a tab of the eCO2 vs aCO2 page)
function ContrastBody({ c }: { c: Contrast }) {
  const idxs = c.rows.map((r) => r.index);
  const [idx, setIdx] = useParam("index", idxs.includes("WI_WBI") ? "WI_WBI" : idxs[0]);
  const std = (r: ContrastRow, v: number) => (r.before_sd ? v / r.before_sd : null);
  const rows: IntervalRow[] = c.rows.map((r) => ({
    id: r.index, label: r.index, mid: std(r, r.effect), lo: std(r, r.ci5), hi: std(r, r.ci95), group: REL_LABEL[relOf(r.index)],
    color: r.ci5 > 0 ? "var(--eco2)" : r.ci95 < 0 ? "var(--aco2)" : "var(--ink-3)",
    tip: <div className="t-row"><span>In index units</span><b>{fmtSigned(r.effect, 4)}</b></div>,
  }));
  const up = c.rows.filter((r) => r.ci5 > 0).length, down = c.rows.filter((r) => r.ci95 < 0).length;
  const r0 = c.rows[0];
  const x = (c.diff?.days ?? []).map(dateOf);
  const vals = c.diff?.values[idx] ?? [];
  return (
    <>
      <Takeaways items={[
        { label: "Cameras and arrays", value: Object.entries(c.map).map(([k, v]) => `${k} = ${v}`).join(", "), note: "A6 is an eCO2 array and A5 an aCO2 array, so the contrast is eCO2 minus aCO2." },
        { label: "Trusted indices that shift", value: `${up} up, ${down} down`, note: `Of ${c.rows.length}; the rest have intervals that include zero. Weekly block bootstrap, 90%.` },
        { label: "Soil under the two arrays", value: r0?.soil_vwc20_diff_after != null ? `${fmtSigned(r0.soil_vwc20_diff_after, 2)} points` : "-",
          note: r0?.soil_vwc20_diff_before != null ? `A6 minus A5 moisture at 20 cm after leaf-out (before: ${fmtSigned(r0.soil_vwc20_diff_before, 2)}). Water, not only CO2, can drive a difference.` : undefined },
      ]} />
      <div className="grid g2">
        <Frame title="Change in the camera difference after leaf-out" subtitle="(A6 minus A5 after 15 May) minus (A6 minus A5 before April), in units of the before-period scatter. Orange: A6 rose relative to A5." prov="result" source="camera_contrast.csv"
          table={{ rows: c.rows as unknown as Record<string, unknown>[], file: "camera_contrast.csv" }}>
          <IntervalPlot rows={rows} refValue={0} refLabel="no change" label="Contrast by index" format={(q) => fmtSigned(q, 1)} />
        </Frame>
        <Frame title={`Daily difference: ${idx}`} subtitle="Camera 246 (A6) minus camera 245 (A5), daily camera medians; shaded: the before and after windows" prov="result" source={c.source_table ?? "indices table"}
          toolbar={<Select label="Index" value={idx} onChange={setIdx} options={indexOptions(idxs)} />}
          table={{ rows: (c.diff?.days ?? []).map((d, i) => ({ day: d, diff: vals[i] })), file: `contrast_${idx}.csv` }}>
          <LineChart x={x} height={300} zero format={(q) => fmtSigned(q, 3)}
            rules={[{ date: dateOf("2026-01-01"), label: "Before", color: "var(--ink-3)", span: [dateOf("2026-01-01"), dateOf("2026-03-31")] }, { date: dateOf("2026-05-15"), label: "After", color: "var(--eco2)", span: [dateOf("2026-05-15"), x[x.length - 1] ?? dateOf("2026-06-03")] }]}
            series={[{ id: "d", label: "A6 minus A5", color: "var(--eco2)", values: rolling(vals, 3) }]} />
        </Frame>
      </div>
      <div className="callout warn" style={{ marginTop: 20 }}>
        <b>How to read this.</b> Each camera sees one array, from its own position and angle, over a different mix of trees. A shift after leaf-out is consistent with an eCO2 effect but cannot prove one. The leaf-trait ground truth (3 against 3 arrays) carries the treatment claim; this page shows whether the cameras point the same way.
      </div>
    </>
  );
}

// =================================================================== Weather-adjusted indices
export function WeatherAdjustPage() {
  const { data, envs, error } = useAll<{ w: Wadj }>({ w: "bifor_wadj.json" });
  return (
    <>
      <PageHead title="Weather-adjusted indices" lede="Much of the day-to-day wobble in the index curves is the sky, not the trees. Using BIFoR's light and humidity records, that part is measured and taken out while the season itself is left alone." />
      <SourceStrip envs={[envs.w]} />
      <Gate error={error} ready={!!data} what="adjustment results">{() => <WadjBody w={data!.w} />}</Gate>
    </>
  );
}

function WadjBody({ w }: { w: Wadj }) {
  const trusted = TRUSTED.filter((k) => w.summary.some((r) => r.index === k));
  const [idx, setIdx] = useParam("index", "WI_WBI");
  const [cam, setCam] = useState<"245" | "246">("246");
  const r2 = trusted.flatMap((k) => w.summary.filter((r) => r.index === k).map((r) => r.r2_week_out));
  const nr = trusted.flatMap((k) => w.summary.filter((r) => r.index === k).map((r) => r.noise_reduction_pct));
  const ser = w.series?.[cam];
  const x = (ser?.days ?? []).map(dateOf);
  const on = (w.onsets ?? []).filter((r) => r.index === "WI_WBI");
  const shift = ["245", "246"].map((c) => {
    const a = on.find((r) => r.camera === c && r.table !== "weather-adjusted"), b = on.find((r) => r.camera === c && r.table === "weather-adjusted");
    return a && b ? doy(b.onset_median) - doy(a.onset_median) : null;
  }).filter((v): v is number => v != null);
  const onRows: IntervalRow[] = [...on].sort((a, b) => a.camera.localeCompare(b.camera) || (a.table === "weather-adjusted" ? 1 : -1)).map((r) => ({ id: `${r.camera}${r.table}`, label: `Cam ${r.camera}, ${r.table === "weather-adjusted" ? "adjusted" : "raw"}`, mid: doy(r.onset_median), lo: doy(r.onset_5pct), hi: doy(r.onset_95pct), color: camColor(r.camera), hollow: r.table !== "weather-adjusted", group: `Camera ${r.camera}` }));
  return (
    <>
      <Takeaways items={[
        { label: "Noise explained by the sky", value: r2.length ? `median ${pctPts(100 * d3.median(r2)!)}` : "-",
          note: r2.length ? `Held-out R2 (leave one week out), trusted indices and both cameras; middle half ${pctPts(100 * d3.quantile(r2, 0.25)!)} to ${pctPts(100 * d3.quantile(r2, 0.75)!)}. Sun angle alone explained 0.2 to 2.6%.` : undefined },
        { label: "Day-to-day noise removed", value: nr.length ? `median ${pctPts(d3.median(nr)!)}` : "-", note: "Standard deviation of day-to-day changes, before against after." },
        { label: "WI_WBI onset after adjustment", value: shift.length ? `${shift.map((s) => (s > 0 ? `+${s}` : `${s}`)).join(" / ")} days` : "-",
          note: "Cameras 245 / 246, with a narrower interval: less noise lets the onset be seen sooner." },
      ]} />
      <div className="grid g2">
        <Frame title="How much of the noise is sky?" subtitle="Leave-one-week-out R2 of clearness and air vapour on the day-to-day residuals" prov="result" source="weather_adjust_summary.csv"
          table={{ rows: w.summary as unknown as Record<string, unknown>[], file: "weather_adjust_summary.csv" }}>
          <DotPlot label="Held-out R2" domain={[0, 1]} refValue={0} format={(q) => q.toFixed(2)} groupOf={(k) => REL_LABEL[relOf(k)]}
            measures={[{ key: "245", label: "Camera 245", color: camColor("245") }, { key: "246", label: "Camera 246", color: camColor("246"), shape: "square" }]}
            rows={trusted.map((k) => ({ id: k, label: k, values: Object.fromEntries(["245", "246"].map((c) => [c, w.summary.find((r) => r.index === k && r.camera === c)?.r2_week_out ?? null])) }))} />
          <Legend items={[{ label: "Camera 245 (circle)", color: camColor("245") }, { label: "Camera 246 (square)", color: camColor("246") }]} />
        </Frame>
        <Frame title={`${idx}, camera ${cam}: before and after`} subtitle="Camera median per day. The adjusted curve keeps the season and drops the cloudy-day dips and bright-day spikes." prov="result" source={`${w.raw_source ?? "indices_daily.csv"}, indices_daily_wadj.csv`}
          toolbar={<div className="filters" style={{ margin: 0 }}>
            <Select label="Index" value={idx} onChange={setIdx} options={indexOptions(trusted)} />
            <Seg label="Camera" value={cam} onChange={(c) => setCam(c as "245" | "246")} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
          </div>}>
          {ser ? <><LineChart x={x} height={300} format={(q) => fmtNum(q)} series={[
            { id: "raw", label: "Before adjustment", color: "var(--ink-3)", values: ser.raw[idx] ?? [], muted: true },
            { id: "adj", label: "Weather-adjusted", color: camColor(cam), values: ser.adj[idx] ?? [], width: 2 },
          ]} /><Legend items={[{ label: "Before adjustment", color: "var(--ink-3)" }, { label: "Weather-adjusted", color: camColor(cam) }]} /></> : <div className="chart-empty">Series not in this build.</div>}
        </Frame>
      </div>
      {onRows.length > 0 && <div style={{ marginTop: 20 }}>
        <Frame title="WI_WBI onset before and after adjustment" subtitle="Gaussian-process onset with 90% interval; hollow = before adjustment" prov="result" source="gp_onset_WI_WBI.csv, gp_onset_wadj_WI_WBI.csv">
          <IntervalPlot rows={onRows} label="Onset dates" format={dateFromDoy} />
        </Frame>
      </div>}
    </>
  );
}

// =================================================================== Multimodal models
const SHORT: Record<string, string> = { ridge_ar: "Ridge 0", ridge_ar_tuned: "Ridge", ridge_mm: "Ridge+WS", ridge_mm_future: "Ridge+FW", lstm: "LSTM", lstm_mm: "LSTM+WS", fusion: "Fusion" };
const MODEL_INFO: Record<string, { label: string; color: string; what: string; deep?: boolean }> = {
  persistence: { label: "Persistence", color: "var(--ink-3)", what: "Tomorrow = today. The bar every model has to clear." },
  ridge_ar: { label: "Ridge, spectral (baseline)", color: "var(--line-strong)", what: "Linear model on the tile's own past and the camera curve, penalty fixed at 1 (the earlier baseline)." },
  ridge_ar_tuned: { label: "Ridge, spectral", color: "var(--ridge)", what: "Same inputs, penalty chosen on the validation block. The reference for every gain." },
  ridge_mm: { label: "Ridge + weather + soil", color: "var(--cat-3)", what: "Adds the past 14 days of sky, warmth, VPD, rain and soil drawdown." },
  ridge_mm_future: { label: "Ridge + forecast-day weather", color: "var(--cat-4)", what: "Also sees the observed weather of the forecast days, standing in for a perfect weather forecast." },
  lstm: { label: "LSTM, spectral", color: "var(--lstm)", what: "The existing LSTM on spectral inputs only.", deep: true },
  lstm_mm: { label: "LSTM + weather + soil", color: "var(--cat-2)", what: "Same LSTM with the driver channels added (early fusion).", deep: true },
  fusion: { label: "Fusion network", color: "var(--accent)", what: "LSTM over the past plus a dense branch over the forecast days' weather, joined before the output (late fusion).", deep: true },
};
const MODEL_ORDER = Object.keys(MODEL_INFO);

export function MultimodalPage() {
  const { data, envs, error } = useAll<{ m: MM }>({ m: "bifor_multimodal.json" });
  return (
    <>
      <PageHead title="Multimodal models" lede="Hyperspectral tile series plus BIFoR weather and soil, in one forecasting model. Same forecast start dates, horizons and 'tomorrow = today' yardstick as the existing forecasting page, so the numbers compare directly." />
      <SourceStrip envs={[envs.m]} />
      <Gate error={error} ready={!!data} what="model results">{() => <MMBody m={data!.m} />}</Gate>
    </>
  );
}

function MMBody({ m }: { m: MM }) {
  const runs = Object.keys(m);
  const [run, setRun] = useState(runs[0]);
  const [h, setH] = useState("7");
  const [cam, setCam] = useState<"both" | "245" | "246">("both");
  const R = m[run] ?? m[runs[0]];
  const res = R.results.filter((r) => !r.dropped_group && (cam === "both" || r.camera === cam));
  const models = MODEL_ORDER.filter((k) => res.some((r) => r.model === k));
  const missingDeep = MODEL_ORDER.filter((k) => MODEL_INFO[k].deep && !models.includes(k));
  const idxs = TRUSTED.filter((k) => res.some((r) => r.index === k));
  const skill = (k: string, mod: string, hh: number) => { const v = res.filter((r) => r.index === k && r.model === mod && r.h === hh).map((r) => r.skill_vs_persistence); return v.length ? mean(v) : null; };
  const overall = (mod: string, hh: number) => mean(idxs.map((k) => skill(k, mod, hh)).filter((v): v is number => v != null));
  const H = [1, 7, 14];
  const best = H.map((hh) => models.filter((k) => k !== "persistence").map((k) => ({ k, v: overall(k, hh) })).sort((a, b) => b.v - a.v)[0]);
  const gains = R.gain.filter((g) => !g.dropped_group && g.h === +h && (cam === "both" || g.camera === cam));
  const gModels = models.filter((k) => !["persistence", "ridge_ar_tuned"].includes(k));
  const [gm, setGm] = useState(gModels.includes("fusion") ? "fusion" : gModels.includes("ridge_mm_future") ? "ridge_mm_future" : gModels[0]);
  const gRows: IntervalRow[] = idxs.map((k) => {
    const g = gains.filter((x) => x.index === k && x.model === gm);
    const mid = g.length ? mean(g.map((x) => x.gain_vs_ridge_ar_tuned)) : null, lo = g.length ? mean(g.map((x) => x.ci5)) : null, hi = g.length ? mean(g.map((x) => x.ci95)) : null;
    return { id: k, label: k, mid, lo, hi, group: REL_LABEL[relOf(k)], color: lo != null && lo > 0 ? "var(--good)" : hi != null && hi < 0 ? "var(--bad)" : "var(--ink-3)" };
  });
  const ablated = Array.from(new Set(R.results.filter((r) => r.dropped_group).map((r) => r.dropped_group)));
  const bars = models.filter((k) => k !== "persistence").map((k) => ({ id: k, label: MODEL_INFO[k].label, color: MODEL_INFO[k].color, values: H.map((hh) => overall(k, hh)) }));
  return (
    <>
      <Takeaways items={best.map((b, i) => ({ label: `Best at ${H[i]} day${H[i] > 1 ? "s" : ""}`, value: b ? MODEL_INFO[b.k].label : "-", note: b ? `Mean skill ${sk(b.v)} over ${idxs.length} trusted indices, four start dates${cam === "both" ? " and both cameras" : ""}.` : undefined, tone: b && b.v > 0 ? "good" as const : "warn" as const }))} />
      {missingDeep.length > 0 && <div className="callout warn" style={{ marginBottom: 16 }}>
        <b>Neural models not in this build yet:</b> {missingDeep.map((k) => MODEL_INFO[k].label).join(", ")}. They train on the GPU machine: run <code>pipeline\canopy_bifor.ps1</code> without <code>-SkipDeep</code>, then rebuild the site. Everything else on this page updates by itself.
      </div>}
      <div className="filters">
        {runs.length > 1 && <Seg label="Input table" value={run} onChange={setRun} options={runs.map((r) => ({ value: r, label: r === "wadj" ? "Weather-adjusted" : "Sun-adjusted" }))} />}
        <Seg label="Horizon" value={h} onChange={setH} options={H.map((hh) => ({ value: String(hh), label: `${hh} d` }))} />
        <Seg label="Camera" value={cam} onChange={(c) => setCam(c as "both" | "245" | "246")} options={[{ value: "both", label: "Both" }, { value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
      </div>
      <div className="grid g2">
        <Frame title={`Skill by index and model, ${h}-day forecasts`} subtitle="Mean over start dates. Green: beats 'tomorrow = today'. Brown: worse." prov="result" source="multimodal_results_all.csv"
          table={{ rows: idxs.map((k) => ({ index: k, ...Object.fromEntries(models.map((mod) => [mod, skill(k, mod, +h)])) })), file: `multimodal_skill_h${h}.csv` }}>
          <Matrix rows={idxs} cols={models.filter((k) => k !== "persistence").map((k) => SHORT[k] ?? k)} label="Skill" limit={1} format={sk} groupOf={(k) => REL_LABEL[relOf(k)]}
            value={(k, col) => skill(k, models.find((mm) => (SHORT[mm] ?? mm) === col)!, +h)} />
          <p className="small muted" style={{ marginTop: 8 }}>Ridge 0: fixed-penalty baseline. WS: past weather and soil. FW: weather of the forecast days. Details under "The models".</p>
        </Frame>
        <Frame title="Gain over spectral-only ridge" subtitle="Skill difference with a bootstrap over forecast days (mean of the per-start-date intervals). Green: interval above zero." prov="result" source="multimodal_gain_all.csv"
          toolbar={<Select label="Model" value={gm} onChange={setGm} options={gModels.map((k) => ({ value: k, label: MODEL_INFO[k].label }))} />}>
          <IntervalPlot rows={gRows} refValue={0} refLabel="same as ridge" label="Gain by index" format={sk} />
        </Frame>
      </div>
      <div style={{ marginTop: 20 }}>
        <Frame title="All models at each horizon" subtitle={`Mean skill over the ${idxs.length} trusted indices`} prov="result" source="multimodal_results_all.csv"
          table={{ rows: bars.map((b) => ({ model: b.label, h1: b.values[0], h7: b.values[1], h14: b.values[2] })), file: "multimodal_by_horizon.csv" }}>
          <BarChart categories={H.map((hh) => `${hh} day${hh > 1 ? "s" : ""}`)} series={bars.map((b) => ({ ...b, values: b.values.map((v) => (Number.isFinite(v) ? v : 0)) }))} mode="group" height={280} format={sk} />
          <Legend items={bars.map((b) => ({ label: b.label, color: b.color, box: true }))} />
        </Frame>
      </div>
      {ablated.length > 0 && <AblationMM R={R} idxs={idxs} groups={ablated} h={+h} />}
      <SectionTitle title="The models" />
      <div className="grid g2">
        {MODEL_ORDER.map((k) => (
          <div className="card" key={k} style={{ padding: 16 }}>
            <div className="camlabel"><span className="swatch" style={{ ["--c" as string]: MODEL_INFO[k].color }} /><b>{MODEL_INFO[k].label}</b> <span className="small muted">({SHORT[k] ?? "Persistence"})</span> {!models.includes(k) && <span className="small muted">(not in this build)</span>}</div>
            <p className="small muted" style={{ margin: "6px 0 0" }}>{MODEL_INFO[k].what}</p>
          </div>
        ))}
      </div>
      {R.info && <p className="small muted" style={{ marginTop: 12 }}>Drivers: {R.info.drivers.join(", ")}. Window {R.info.window} days. Trained on {R.info.device === "n/a" ? "CPU (ridge only)" : R.info.device}. Input table: {R.info.source}.</p>}
    </>
  );
}

function AblationMM({ R, idxs, groups, h }: { R: MMRun; idxs: string[]; groups: string[]; h: number }) {
  const deep = ["fusion", "lstm_mm", "ridge_mm_future", "ridge_mm"].find((k) => R.results.some((r) => r.model === k && r.dropped_group));
  if (!deep) return null;
  const v = (k: string, g: string) => { const xs = R.results.filter((r) => r.index === k && r.model === deep && r.h === h && r.dropped_group === g).map((r) => r.skill_vs_persistence); return xs.length ? mean(xs) : null; };
  return (
    <div style={{ marginTop: 20 }}>
      <Frame title={`Which inputs matter? ${MODEL_INFO[deep].label}, ${h}-day`} subtitle="Skill with every driver group, and with each group left out in turn" prov="result" source="multimodal_results_all.csv (ablation)">
        <DotPlot label="Skill" format={sk} refLabel="persistence" groupOf={(k) => REL_LABEL[relOf(k)]}
          measures={[{ key: "", label: "All drivers", color: MODEL_INFO[deep].color }, ...groups.map((g, i) => ({ key: g, label: `Without ${g}`, color: ["var(--cat-3)", "var(--cat-4)", "var(--cat-1)", "var(--ink-3)"][i % 4], shape: "square" as const }))]}
          rows={idxs.map((k) => ({ id: k, label: k, values: Object.fromEntries(["", ...groups].map((g) => [g, v(k, g)])) }))} />
      </Frame>
    </div>
  );
}
