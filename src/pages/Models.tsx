import * as d3 from "d3";
import { useMemo, useState } from "react";
import { CamLabel, Frame, PageHead, SectionTitle, Seg, Select, Tabs, Takeaways } from "../components/ui";
import { BarChart } from "../charts/BarChart";
import { DotPlot } from "../charts/DotPlot";
import { Legend } from "../charts/LineChart";
import { Matrix } from "../charts/Matrix";
import { fmtPct } from "../lib/format";
import { ALL, Gate, indexOptions, REL_LABEL, relOf, TRUSTED, useAll } from "./shared";
import { useParam } from "../lib/hooks";

interface Run { key: string; label: string; description: string; indices: number; cases: number; median_lstm: number; median_ridge: number; lstm_beats_persistence: number; lstm_beats_ridge: number }
type Row = [string, string, string, string, number, number, number];
interface EvalRow { camera: string; h: number; model: string; MAE: number; RMSE: number; n: number; skill_vs_persistence: number }
interface Models { runs: Run[]; rows: Row[]; row_fields: string[]; rolling_eval: Record<string, EvalRow[]>; rolling_eval_lstm?: Record<string, EvalRow[]> }

const sk = (v: number) => d3.format("+.2f")(v).replace("-", "-");
const MODEL_LABEL: Record<string, string> = { lstm: "LSTM", ridge_ar: "Ridge (linear AR)", gp: "Gaussian process", holt: "Holt trend", drift14: "14-day drift", persistence: "Persistence" };
const MODEL_COLOR: Record<string, string> = { lstm: "var(--lstm)", ridge_ar: "var(--ridge)", gp: "var(--cat-3)", holt: "var(--cat-4)", drift14: "var(--ink-3)" };

export function ModelsPage() {
  const { data, error } = useAll<{ m: Models }>({ m: "models.json" });
  const [run, setRun] = useState("dense");
  const [cam, setCam] = useState<"both" | "245" | "246">("both");
  const [metric, setMetric] = useState<"lstm" | "ridge" | "diff">("lstm");
  return (
    <>
      <PageHead title="Forecasting" lede="Can a neural network forecast the index series better than simple baselines? Skill compares each model with 'tomorrow = today': above 0 beats it, 1 would be perfect." />
      <Gate error={error} ready={!!data} what="model results">{() => {
        const m = data!.m;
        if (!m.runs.length) return (<><div className="callout warn"><b>No LSTM runs in this build.</b> The LSTM stage was skipped or failed; run <code>run_all.ps1</code> without <code>-SkipLstm</code> to add it. The classical method comparison is below.</div>
          <SectionTitle title="Method comparison, every index" /><RollingEval ev={m.rolling_eval} evL={m.rolling_eval_lstm ?? {}} /></>);
        return <ModelsBody m={m} run={run} setRun={setRun} cam={cam} setCam={setCam} metric={metric} setMetric={setMetric} />;
      }}</Gate>
    </>
  );
}

function ModelsBody({ m, run, setRun, cam, setCam, metric, setMetric }: { m: Models; run: string; setRun: (r: string) => void; cam: "both" | "245" | "246"; setCam: (c: "both" | "245" | "246") => void; metric: "lstm" | "ridge" | "diff"; setMetric: (v: "lstm" | "ridge" | "diff") => void }) {
  const rows = useMemo(() => m.rows.filter((r) => r[0] === run && (cam === "both" || r[2] === cam)), [m.rows, run, cam]);
  const idxs = useMemo(() => {
    const present = Array.from(new Set(rows.map((r) => r[1])));
    return [...ALL.filter((k) => present.includes(k)), ...present.filter((k) => !ALL.includes(k)).sort()];
  }, [rows]);
  const med = (f: (r: Row) => boolean, col: 5 | 6) => d3.median(rows.filter(f), (r) => r[col]) ?? null;
  const cell = (k: string, h: string) => {
    const hh = +h.replace(/\D/g, "");
    const l = med((r) => r[1] === k && r[4] === hh, 5), g = med((r) => r[1] === k && r[4] === hh, 6);
    return metric === "lstm" ? l : metric === "ridge" ? g : l == null || g == null ? null : l - g;
  };
  const cur = m.runs.find((r) => r.key === run) ?? m.runs[0];
  if (cur.key !== run) setTimeout(() => setRun(cur.key));
  const cuts = Array.from(new Set(rows.map((r) => r[3]))).sort();
  const byCut = ["lstm", "ridge"].map((mod) => ({ id: mod, label: mod === "lstm" ? "LSTM" : "Ridge", color: mod === "lstm" ? "var(--lstm)" : "var(--ridge)", values: cuts.map((c) => d3.median(rows.filter((r) => r[3] === c), (r) => (mod === "lstm" ? r[5] : r[6])) ?? 0) }));
  const [tab, setTab] = useParam("tab", "runs");
  // headline comparison computed from the results, never typed in
  const sumFor = (keys: string[] | null) => m.runs.flatMap((r) => {
    const rr = m.rows.filter((x) => x[0] === r.key && (!keys || keys.includes(x[1])));
    return [{ run: r, model: "LSTM", v: d3.median(rr, (x) => x[5]) ?? NaN, n: rr.length, beat: rr.filter((x) => x[5] > x[6]).length },
            { run: r, model: "Ridge", v: d3.median(rr, (x) => x[6]) ?? NaN, n: rr.length, beat: rr.filter((x) => x[6] > x[5]).length }];
  });
  const bestOf = (xs: ReturnType<typeof sumFor>) => xs.reduce((a, b) => (b.v > a.v ? b : a), xs[0]);
  const bt = bestOf(sumFor(TRUSTED)), ba = bestOf(sumFor(null));
  const allRows = m.rows;
  const beatPers = allRows.length ? allRows.filter((x) => x[5] > 0).length / allRows.length : 0;
  const rival = (b: { run: Run; model: string }, keys: string[] | null) => sumFor(keys).find((x) => x.run.key === b.run.key && x.model !== b.model);
  return (
    <>
      <Takeaways items={[
        { label: "Best on the 14 trusted indices", value: `${bt.model}, ${bt.run.label.toLowerCase()}`, note: <>Median skill {sk(bt.v)}. {rival(bt, TRUSTED)?.model} on the same inputs: {sk(rival(bt, TRUSTED)?.v ?? NaN)}.</> },
        { label: "Best across all 36 indices", value: `${ba.model}, ${ba.run.label.toLowerCase()}`, note: <>Median skill {sk(ba.v)}. {rival(ba, null)?.model} on the same inputs: {sk(rival(ba, null)?.v ?? NaN)}.</>, tone: ba.model === "LSTM" ? undefined : "warn" },
        { label: "LSTM beats 'tomorrow = today'", value: fmtPct(beatPers), note: `of ${allRows.length.toLocaleString("en-GB")} forecasts (all runs, indices, horizons, start dates and cameras).` },
      ]} />
      <Tabs label="Forecasting views" value={tab} onChange={setTab} tabs={[
        { id: "runs", label: "The three runs" },
        { id: "index", label: "By index" },
        { id: "ablation", label: "Does dense input help?" },
        { id: "methods", label: "All models compared" },
      ]} />
      <div className="tabpanel" key={tab}>
        {tab === "runs" && (
          <>
            <div className="grid g3" aria-label="Runs">
              {m.runs.map((r) => (
                <button key={r.key} className="card run-card" aria-pressed={r.key === run} onClick={() => setRun(r.key)}>
                  <span className="eyebrow">{r.label}</span>
                  <span className="small muted">{r.description}</span>
                  <span className="run-nums">
                    <span><b style={{ color: "var(--lstm)" }}>{sk(r.median_lstm)}</b><span className="small muted">LSTM median</span></span>
                    <span><b style={{ color: "var(--ridge)" }}>{sk(r.median_ridge)}</b><span className="small muted">Ridge median</span></span>
                  </span>
                  <span className="small">LSTM beats persistence in <b>{fmtPct(r.lstm_beats_persistence)}</b> and ridge in <b>{fmtPct(r.lstm_beats_ridge)}</b> of {r.cases} cases ({r.indices} indices)</span>
                </button>
              ))}
            </div>
            <div className="callout" style={{ marginTop: 20 }}>
              <b>In short:</b> the LSTM beats 'tomorrow = today' in most forecasts, but the gains are modest. The LSTM does slightly better on the trusted indices; across all 36, the linear model on daily values is as good or better. When the extra within-day inputs are added, the linear model gets worse while the LSTM holds up. One season of data limits what any model can learn, so read these as a comparison of methods, not a forecasting tool.
            </div>
            <div style={{ marginTop: 24 }}>
              <Frame title="Skill by forecast start date" subtitle={`${cur.label}; median over indices, horizons${cam === "both" ? " and cameras" : ""}. Later start dates fall inside the spring rise, where every model struggles.`} prov="result" source="lstm_results_*.csv"
                table={{ rows: cuts.map((c, i) => ({ cut: c, lstm: byCut[0].values[i], ridge: byCut[1].values[i] })), file: `skill_by_cut_${run}.csv` }}>
                <BarChart categories={cuts.map((c) => d3.utcFormat("%-d %b")(new Date(c + "T00:00:00Z")))} series={byCut} mode="group" height={260} format={sk} />
                <Legend items={byCut.map((s) => ({ label: s.label, color: s.color, box: true }))} />
              </Frame>
            </div>
          </>
        )}
        {tab === "index" && (
          <>
            <div className="filters">
              <Seg label="Run" value={run} onChange={setRun} options={m.runs.map((r) => ({ value: r.key, label: r.label }))} />
              <Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "both", label: "Both" }, { value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
              <Seg label="Show" value={metric} onChange={setMetric} options={[{ value: "lstm", label: "LSTM" }, { value: "ridge", label: "Ridge" }, { value: "diff", label: "LSTM - ridge" }]} />
            </div>
            <div className="grid g2">
              <Frame title={metric === "diff" ? "LSTM minus ridge, by horizon" : `${metric === "lstm" ? "LSTM" : "Ridge"} skill by horizon`} subtitle={`${metric === "diff" ? "Green: LSTM better than ridge. Brown: worse." : "Green: better than 'tomorrow = today'. Brown: worse."} Median over start dates and seeds.`} prov="result" source="lstm_results_*.csv"
                table={{ rows: idxs.map((k) => ({ index: k, h1: cell(k, "1 d"), h7: cell(k, "7 d"), h14: cell(k, "14 d") })), file: `skill_${run}_${cam}_${metric}.csv` }}>
                <Matrix rows={idxs} cols={["1 d", "7 d", "14 d"]} value={cell} label={metric === "diff" ? "LSTM - ridge" : "Skill"} limit={1} format={sk} groupOf={(k) => REL_LABEL[relOf(k)]} />
              </Frame>
              <Frame title="LSTM and ridge side by side" subtitle="Median skill per index over all horizons; the grey line joins the two" prov="result" source="lstm_results_*.csv">
                <DotPlot label="Median skill" refLabel="persistence" format={sk} groupOf={(k) => REL_LABEL[relOf(k)]}
                  measures={[{ key: "lstm", label: "LSTM", color: "var(--lstm)" }, { key: "ridge", label: "Ridge", color: "var(--ridge)", shape: "square" }]}
                  rows={idxs.map((k) => ({ id: k, label: k, values: { lstm: med((r) => r[1] === k, 5), ridge: med((r) => r[1] === k, 6) } }))} />
                <Legend items={[{ label: "LSTM (circle)", color: "var(--lstm)" }, { label: "Ridge (square)", color: "var(--ridge)" }]} />
              </Frame>
            </div>
          </>
        )}
        {tab === "ablation" && <Ablation m={m} />}
        {tab === "methods" && <RollingEval ev={m.rolling_eval} evL={m.rolling_eval_lstm ?? {}} />}
      </div>
    </>
  );
}

function Ablation({ m }: { m: Models }) {
  const runs = ["daily", "dense", "nospread"].filter((r) => m.runs.some((x) => x.key === r));
  if (runs.length < 2) return <Frame title="Does the dense input help? (ablation)" prov="result"><div className="chart-empty" style={{ minHeight: 160 }}>Needs at least two LSTM runs.</div></Frame>;
  const idxs = ALL.filter((k) => runs.every((r) => m.rows.some((x) => x[0] === r && x[1] === k)));
  const v = (r: string, k: string) => d3.median(m.rows.filter((x) => x[0] === r && x[1] === k), (x) => x[5]) ?? null;
  const COL: Record<string, string> = { daily: "var(--ink-3)", dense: "var(--lstm)", nospread: "var(--cat-4)" };
  return (
    <Frame title="Does the dense input help? (ablation)" subtitle={`LSTM median skill on the ${idxs.length} indices that all three runs cover`} prov="result" source="lstm_all_results.csv, ablation lstm_results_*.csv"
      table={{ rows: idxs.map((k) => ({ index: k, daily: v("daily", k), dense: v("dense", k), dense_no_spread: v("nospread", k) })), file: "lstm_ablation.csv" }}>
      <DotPlot label="LSTM skill" refLabel="persistence" format={sk} groupOf={(k) => REL_LABEL[relOf(k)]}
        measures={runs.map((r) => ({ key: r, label: m.runs.find((x) => x.key === r)?.label ?? r, color: COL[r], shape: r === "dense" ? "square" : "circle" }))}
        rows={idxs.map((k) => ({ id: k, label: k, values: Object.fromEntries(runs.map((r) => [r, v(r, k)])) }))} />
      <Legend items={runs.map((r) => ({ label: m.runs.find((x) => x.key === r)?.label ?? r, color: COL[r] }))} />
      {idxs.length < ALL.length && <p className="small muted" style={{ marginTop: 6 }}>The no-spread ablation was trained on {idxs.length} indices. The other {ALL.length - idxs.length} appear after a full run of <code>run_all.ps1</code> with the LSTM stage.</p>}
    </Frame>
  );
}

function RollingEval({ ev, evL }: { ev: Record<string, EvalRow[]>; evL: Record<string, EvalRow[]> }) {
  const keys = ALL.filter((k) => ev[k] || evL[k]);
  const [k, setK] = useState(keys.includes("NDRE") ? "NDRE" : keys[0] ?? "NDRE");
  const [cam, setCam] = useState("245");
  const hasL = !!evL[k], hasC = !!ev[k];
  const [variant, setVariant] = useState<"classical" | "lstm">("classical");
  const v = variant === "lstm" && hasL ? "lstm" : hasC ? "classical" : "lstm";
  const rows = ((v === "lstm" ? evL[k] : ev[k]) ?? []).filter((r) => r.camera === cam);
  const models = ["lstm", "ridge_ar", "gp", "holt", "drift14"].filter((mm) => rows.some((r) => r.model === mm));
  const hs = [1, 7, 14];
  const series = models.map((mm) => ({ id: mm, label: MODEL_LABEL[mm], color: MODEL_COLOR[mm], values: hs.map((h) => rows.find((r) => r.model === mm && r.h === h)?.skill_vs_persistence ?? 0) }));
  return (
    <Frame title={`Skill vs persistence by model, ${k}`}
      subtitle={`Camera ${cam}; n = ${rows[0]?.n ?? "-"} forecast origins per horizon${v === "lstm" ? " (LSTM retrained every 7th origin, all models scored on those)" : ""}`}
      prov="result" source={`forecast_eval_${k}.csv`}
      toolbar={<>
        <Select label="Index" value={k} onChange={setK} options={indexOptions(keys)} />
        <Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />
        {hasL && hasC && <Seg label="Models" value={v} onChange={setVariant} options={[{ value: "classical", label: "Classical, all origins" }, { value: "lstm", label: "With LSTM" }]} />}
      </>}
      table={{ rows: rows as unknown as Record<string, unknown>[], file: `forecast_eval_${k}_${cam}_${v}.csv` }}>
      <SignedBars categories={hs.map((h) => `${h}-day horizon`)} series={series} />
      <Legend items={series.map((s) => ({ label: s.label, color: s.color, box: true }))} />
      {!hasL && <p className="small muted" style={{ marginTop: 6 }}>In this build the LSTM version of this comparison exists for {Object.keys(evL).join(" and ") || "no index"}; a full run of <code>run_all.ps1</code> adds it for every index.</p>}
      {relOf(k) === "unreliable" && <div className="callout warn" style={{ marginTop: 10 }}><b>Unreliable index.</b> Forecast skill on an unstable index tells you little about the canopy.</div>}
    </Frame>
  );
}

/** Grouped bars that can go below zero (skill can be negative). */
function SignedBars({ categories, series }: { categories: string[]; series: { id: string; label: string; color: string; values: number[] }[] }) {
  const all = series.flatMap((s) => s.values);
  const lo = Math.min(0, d3.min(all) ?? 0), hi = Math.max(0, d3.max(all) ?? 1);
  return (
    <div className="signed-bars" role="img" aria-label="Skill by model and horizon">
      {categories.map((c, ci) => (
        <div className="sb-group" key={c}>
          <div className="sb-title">{c}</div>
          {series.map((s) => {
            const v = s.values[ci];
            const left = ((Math.min(0, v) - lo) / (hi - lo)) * 100, width = (Math.abs(v) / (hi - lo)) * 100;
            return (
              <div className="sb-row" key={s.id} title={`${s.label}: ${sk(v)}`}>
                <span className="sb-label">{s.label}</span>
                <span className="sb-track"><span className="sb-zero" style={{ left: `${((0 - lo) / (hi - lo)) * 100}%` }} /><span className="sb-bar" style={{ left: `${left}%`, width: `${Math.max(width, 0.4)}%`, background: s.color }} /></span>
                <span className="sb-val">{sk(v)}</span>
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}
