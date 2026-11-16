import { useMemo, useState } from "react";
import { Frame, Icon, PageHead, Seg, Status, Takeaways } from "../components/ui";
import { Legend, LineChart, type LineSeries } from "../charts/LineChart";
import { camColor, Catalog, CatalogEntry, IndexFile, useData } from "../lib/data";
import { useParam } from "../lib/hooks";
import { fmtNum } from "../lib/format";
import { days, Gate } from "./shared";

const REL: Record<CatalogEntry["reliability"], { kind: "good" | "warn" | "bad"; text: string }> = {
  trusted: { kind: "good", text: "Trusted" },
  "use with care": { kind: "warn", text: "Use with care" },
  unreliable: { kind: "bad", text: "Unreliable" },
};
const REL_HELP: Record<CatalogEntry["reliability"], string> = {
  trusted: "Stable in relative mode; the pipeline's original core set for phenology and forecasting. Like every index, it has sun-angle-adjusted values and appears in every analysis.",
  "use with care": "Included in every analysis (adjustment, phenology, factor model, forecasting), but less established for this sensor or partly redundant with a trusted index: check before interpreting.",
  unreliable: "Its denominator collapses or changes sign when bands are relative rather than reflectance. Needs calibration frames before it means anything.",
};

export function IndicesPage() {
  const cat = useData<Catalog>("catalog.json");
  const [key, setKey] = useParam("k", "WI_WBI");
  const [branch, setBranch] = useParam("branch", "all");
  const [q, setQ] = useState("");
  const [rel, setRel] = useParam("rel", "all");
  return (
    <>
      <PageHead title="Vegetation indices" lede="Thirty-six index columns computed from the BIFoR reference document, organised by what they are used to detect. Values are relative to each tile's own 15 March-15 April level." />
      <Gate error={cat.error} ready={!!cat.data} what="index catalogue">{() => {
        const c = cat.data!;
        const list = c.entries.filter((e) => (branch === "all" || e.branches.includes(branch)) && (rel === "all" || e.reliability === rel)
          && (!q || `${e.label} ${e.full} ${e.formula} ${e.uses.join(" ")}`.toLowerCase().includes(q.toLowerCase())));
        const sel = c.entries.find((e) => e.key === key) ?? c.entries[0];
        const n = (r: string) => c.entries.filter((e) => e.reliability === r).length;
        return (
          <>
            <Takeaways items={[
              { label: "Index columns", value: String(c.entries.length), note: "Every one runs through every analysis on this dashboard." },
              { label: "Trusted", value: String(n("trusted")), note: "Stable without calibration. Conclusions rest on these." },
              { label: "Use with care / unreliable", value: `${n("use with care")} / ${n("unreliable")}`, note: "Shown and checked against the trusted set; the unreliable ones need calibration frames.", tone: "warn" },
            ]} />
            <div className="filters" role="search">
              <Seg label="Application" value={branch} onChange={setBranch} options={[{ value: "all", label: "All" }, ...Object.entries(c.branches).map(([k, v]) => ({ value: k, label: v }))]} />
              <Seg label="Reliability" value={rel} onChange={setRel} options={[{ value: "all", label: "Any" }, { value: "trusted", label: "Trusted" }, { value: "use with care", label: "With care" }, { value: "unreliable", label: "Unreliable" }]} />
            </div>
            <div className="grid g-side reverse">
              <section className="card" aria-label="Index list">
                <div className="search"><Icon.search /><input className="input" placeholder="Search name, formula, use..." value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search indices" /></div>
                <div className="index-list">
                  {list.map((e) => (
                    <button key={e.key} className="index-item" aria-pressed={e.key === sel.key} onClick={() => setKey(e.key)}>
                      <span className="nm">{e.label}</span><span className={`dot ${REL[e.reliability].kind}`} title={REL[e.reliability].text} />
                      <span className="fl">{e.full || e.formula}</span>
                    </button>
                  ))}
                  {list.length === 0 && <p className="small muted" style={{ padding: 10 }}>No index matches these filters.</p>}
                </div>
                <div className="small muted" style={{ padding: "8px 14px", borderTop: "1px solid var(--line)" }}>{list.length} of {c.entries.length} shown</div>
              </section>
              <IndexDetail entry={sel} branches={c.branches} />
            </div>
          </>
        );
      }}</Gate>
    </>
  );
}

function IndexDetail({ entry, branches }: { entry: CatalogEntry; branches: Record<string, string> }) {
  const f = useData<IndexFile>(`indices/${entry.key}.json`);
  const [mode, setMode] = useState<"raw" | "adj">("adj");
  const [cams, setCams] = useState<"both" | "245" | "246">("both");
  return (
    <div className="stack">
      <section className="card card-pad" aria-label={`${entry.label} definition`}>
        <div className="detail-head">
          <div><h2>{entry.label}</h2><p className="muted">{entry.full}</p></div>
          <span title={REL_HELP[entry.reliability]}><Status kind={REL[entry.reliability].kind}>{REL[entry.reliability].text}</Status></span>
        </div>
        <div className="grid g2" style={{ marginTop: 12 }}>
          <div>
            <div className="small muted">Formula used here (nearest band centres)</div>
            <div className="formula">{entry.formula || "-"}</div>
            {entry.literature_formula && <><div className="small muted" style={{ marginTop: 8 }}>Original literature form ({entry.literature_formula.name})</div><div className="formula">{entry.literature_formula.formula}</div></>}
          </div>
          <div>
            <div className="small muted">Used to detect</div>
            <ul className="uses">{entry.uses.map((u, i) => <li key={i}>{u}</li>)}</ul>
            <div className="small muted" style={{ marginTop: 6 }}>Applications: {entry.branches.map((b) => branches[b]).join(", ") || "-"}</div>
          </div>
        </div>
        <p className="small" style={{ marginTop: 10 }}>{REL_HELP[entry.reliability]}</p>
        {entry.reference && <p className="small muted" style={{ marginTop: 6 }}>Reference: {entry.link ? <a href={entry.link} target="_blank" rel="noreferrer">{entry.reference} <Icon.external /></a> : entry.reference}</p>}
      </section>
      <Gate error={f.error} ready={!!f.data} what={`${entry.label} time series`}>{() => {
        const d = f.data!;
        const hasAdj = Object.values(d.cameras).every((c) => !!c.adj);
        const m = hasAdj ? mode : "raw";
        const x = days(d);
        const pick = (c: string) => (m === "adj" ? d.cameras[c].adj! : d.cameras[c]);
        const shown = cams === "both" ? ["245", "246"] : [cams];
        const series: LineSeries[] = [];
        if (cams !== "both") {
          const s = pick(cams);
          s.tiles.forEach((t, i) => series.push({ id: `t${s.tile_ids[i]}`, label: `Tile ${s.tile_ids[i]}`, color: "var(--ink-3)", values: t, width: 0.8, muted: true }));
        }
        shown.forEach((c) => { const s = pick(c); series.push({ id: c, label: `Camera ${c} median`, color: camColor(c), values: s.median, band: { lo: s.q25, hi: s.q75 } }); });
        const rows = d.days.map((day, i) => ({ day, ...Object.fromEntries(shown.flatMap((c) => { const s = pick(c); return [[`cam${c}_median`, s.median[i]], [`cam${c}_q25`, s.q25[i]], [`cam${c}_q75`, s.q75[i]]]; })) }));
        const sdSeries = hasAdj && m === "adj" ? shown.map((c) => ({ id: c, label: `Camera ${c}`, color: camColor(c), values: d.cameras[c].adj!.within_day_sd ?? [] })) : [];
        return (
          <>
            <Frame title={`${entry.label} over the season`} subtitle={cams === "both" ? "Scene median of canopy tiles; band = 25th-75th percentile of tiles" : `Camera ${cams}: thin grey lines are individual tiles (7-day rolling median)`}
              prov="result" source={f.env?.source} foot={f.env?.note}
              toolbar={<>
                <Seg label="Cameras" value={cams} onChange={setCams} options={[{ value: "both", label: "Both cameras" }, { value: "245", label: "245 + tiles" }, { value: "246", label: "246 + tiles" }]} />
                {hasAdj ? <Seg label="Values" value={mode} onChange={setMode} options={[{ value: "adj", label: "Sun-angle adjusted" }, { value: "raw", label: "Raw daily" }]} />
                  : <span className="small muted">Raw daily values only</span>}
              </>}
              table={{ rows, file: `${entry.key}_${m}.csv` }}>
              <LineChart x={x} series={series} height={320} format={(v) => fmtNum(v)} />
              <Legend items={[...shown.map((c) => ({ label: `Camera ${c}`, color: camColor(c) })), ...(cams === "both" ? [{ label: "Tile spread (IQR)", color: "var(--ink-3)", band: true }] : [{ label: "Individual tiles", color: "var(--ink-3)" }])]} />
              {entry.reliability === "unreliable" && <div className="callout warn" style={{ marginTop: 10 }}><b>Don't read too much into this curve.</b> Without calibration frames this index's denominator is unstable; it is shown for completeness only.</div>}
            </Frame>
            {sdSeries.length > 0 && (
              <Frame title="Within-day spread" subtitle="Median over tiles of each tile's frame-to-frame standard deviation within the day, after sun-angle adjustment: a proxy for cloud and changing light" prov="result" source="indices_daily_adj.csv">
                <LineChart x={x} series={sdSeries} height={180} presets={false} format={(v) => fmtNum(v)} />
              </Frame>
            )}
          </>
        );
      }}</Gate>
    </div>
  );
}

export function useIndexOptions() {
  const cat = useData<Catalog>("catalog.json");
  return useMemo(() => (cat.data?.entries ?? []).map((e) => ({ value: e.key, label: e.label })), [cat.data]);
}
