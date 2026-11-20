import { CamLabel, Frame, PageHead, Select, Seg, Tabs, Takeaways } from "../components/ui";
import { DotPlot } from "../charts/DotPlot";
import { Legend } from "../charts/LineChart";
import { XYChart } from "../charts/XYChart";
import { camColor } from "../lib/data";
import { useParam } from "../lib/hooks";
import { fmtNum } from "../lib/format";
import { ALL, byRel, Gate, indexOptions, REL_LABEL, relOf, TRUSTED, useAll } from "./shared";
import { useState } from "react";

interface Summ { camera: string; index: string; days_used: number; within_day_R2: number; season_change_raw: number; season_change_adj: number; share_due_to_sun_angle: number; daily_noise_raw: number; daily_noise_adj: number; noise_reduction_pct: number }
interface Elev { summary: Summ[]; curves: Record<string, Record<string, { elev: number[]; h: number[]; slope: number[] }>> }

export function IlluminationPage() {
  const { data, error } = useAll<{ el: Elev }>({ el: "elevation.json" });
  const [idx, setIdx] = useParam("k", "WI_WBI");
  const [rel, setRel] = useState("all");
  const [tab, setTab] = useParam("tab", "rise");
  return (
    <>
      <PageHead title="Illumination" lede="Does the height of the sun drive the index values? The dense stage fitted every index's within-day response to solar elevation on 575,502 tile-frames between 10:00 and 14:00 UTC." />
      <Gate error={error} ready={!!data} what="illumination results">{() => {
        const { el } = data!;
        const s = el.summary;
        const tr = s.filter((r) => relOf(r.index) === "trusted");
        const r2 = tr.map((r) => r.within_day_R2 * 100);
        const nr = tr.map((r) => r.noise_reduction_pct);
        const get = (k: string, c: string, f: keyof Summ) => (s.find((r) => r.index === k && r.camera === c)?.[f] as number) ?? null;
        const curve = el.curves[idx] ?? el.curves.WI_WBI;
        const keys = byRel(ALL.filter((k) => s.some((r) => r.index === k)), rel);
        const rise = (k: string, c: string) => { const r = s.find((x) => x.index === k && x.camera === c); return r && Math.abs(r.season_change_raw) > 1e-9 ? (r.season_change_adj / r.season_change_raw - 1) * 100 : null; };
        const greens = TRUSTED.filter((k) => !["WI_WBI", "kNDVI", "Ctr5"].includes(k)).flatMap((k) => ["245", "246"].map((c) => rise(k, c))).filter((v): v is number => v != null);
        const mark = (k: string) => k;
        const pct = (v: number) => `${v.toFixed(1)} %`.replace("-", "-");
        return (
          <>
            <Takeaways items={[
              { label: "Sun angle and frame-to-frame variation", value: `${Math.min(...r2).toFixed(1)} to ${Math.max(...r2).toFixed(1)} %`, note: "of within-day variation explained by sun elevation (trusted indices, both cameras). A small effect." },
              { label: "Day-to-day noise removed", value: `${Math.min(...nr).toFixed(1)} to ${Math.max(...nr).toFixed(1)} %`, note: "Adjusting for sun angle barely changes the day-to-day scatter." },
              { label: "Effect on the size of the spring rise", value: `+${Math.round(Math.min(...greens))} to +${Math.round(Math.max(...greens))} %`, note: "Greenness and red-edge indices rise more once sun angle is taken out. The raw series understate the rise.", tone: "warn" },
            ]} />

            <div className="callout warn" style={{ marginBottom: 28 }}>
              <b>In short:</b> sun elevation explains little of the frame-to-frame variation (R² 0.2-2.6 % for the trusted indices) and removing it barely changes day-to-day noise.
              But midday elevation climbs through the spring, so for most greenness and red-edge indices the adjusted spring rise is clearly larger than the raw one: the raw series understate the rise.
              The water index (WI/WBI) changes much less. The adjustment assumes the elevation response does not depend on canopy state or sky condition, so read the size of the rise with that caveat. Raw and adjusted onset dates are compared side by side on <a href="#/spatial">Spatial &amp; phenology</a>. Cameras: <CamLabel c="245" />, <CamLabel c="246" />.
            </div>
            <Tabs label="Illumination views" value={tab} onChange={setTab} tabs={[
              { id: "rise", label: "Effect on the spring rise" },
              { id: "curve", label: "Response curve" },
              { id: "r2", label: "Variance explained" },
              { id: "noise", label: "Noise removed" },
            ]} />
            <div className="tabpanel" key={tab}>
              {tab === "curve" && <div className="narrow">
              <Frame title={`${idx}: fitted response to sun elevation`} subtitle="Fitted within-day change in the index, relative to the lowest elevation in the fit; this is what the adjustment removes"
                prov="result" source="elevation_response.csv"
                toolbar={<Select label="Index" value={idx} onChange={setIdx} options={indexOptions(ALL.filter((k) => el.curves[k]))} />}
                table={{ rows: curve["245"].elev.map((e, i) => ({ elevation_deg: e, cam245: curve["245"].h[i], cam246: curve["246"]?.h[i] ?? null })), file: `elevation_response_${idx}.csv` }}>
                <XYChart x={curve["245"].elev} xLabel="Solar elevation (°)" zero height={340} format={(v) => fmtNum(v)} xFormat={(v) => `${v}°`}
                  series={["245", "246"].filter((c) => curve[c]).map((c) => ({ id: c, label: `Camera ${c}`, color: camColor(c), values: curve[c].h }))} />
                <Legend items={["245", "246"].map((c) => ({ label: `Camera ${c}`, color: camColor(c) }))} />
              </Frame>
              </div>}
              {tab === "rise" && <>
            <div className="filters">
              <Seg label="Reliability" value={rel} onChange={setRel} options={[{ value: "all", label: "All indices" }, { value: "trusted", label: "Trusted" }, { value: "care", label: "Use with care" }, { value: "unreliable", label: "Unreliable" }]} />
            </div>
              <Frame title="How much does the adjustment change the spring rise?" subtitle="Season change after adjustment vs before, in %; season change = median of the last 14 days minus 15 Mar-15 Apr. Positive = the sun angle was hiding part of the rise."
                prov="result" source="elevation_summary.csv"
                table={{ rows: s.map((r) => ({ ...r, adjusted_vs_raw_pct: Math.abs(r.season_change_raw) > 1e-9 ? (r.season_change_adj / r.season_change_raw - 1) * 100 : null })) as unknown as Record<string, unknown>[], file: "elevation_summary.csv" }}>
                <DotPlot label="Adjusted vs raw season change" refValue={0} format={pct} domain={[-100, 100]} groupOf={(k) => REL_LABEL[relOf(k)]}
                  measures={[{ key: "245", label: "Camera 245", color: camColor("245") }, { key: "246", label: "Camera 246", color: camColor("246"), shape: "square" }]}
                  rows={keys.map((k) => ({ id: k, label: mark(k), values: { "245": rise(k, "245"), "246": rise(k, "246") } }))} />
                <Legend items={[{ label: "Camera 245 (circle)", color: camColor("245") }, { label: "Camera 246 (square)", color: camColor("246") }]} />
                {(() => { const off = keys.flatMap((k) => ["245", "246"].filter((c) => Math.abs(rise(k, c) ?? 0) > 100).map((c) => `${k} ${c}`)); return off.length > 0 && (
                  <p className="small muted" style={{ marginTop: 6 }}>Axis cut at ±100 %. Arrows ({off.length}) mark indices whose raw season change is close to zero, so the ratio is unstable: {off.join(", ")}. Exact values are in the table.</p>); })()}
              </Frame>
              </>}
              {tab === "r2" && <>
            <div className="filters">
              <Seg label="Reliability" value={rel} onChange={setRel} options={[{ value: "all", label: "All indices" }, { value: "trusted", label: "Trusted" }, { value: "care", label: "Use with care" }, { value: "unreliable", label: "Unreliable" }]} />
            </div>
              <Frame title="Within-day variance explained (R²)" subtitle="Per index and camera" prov="result" source="elevation_summary.csv">
                <DotPlot label="Within-day R²" format={pct} groupOf={(k) => REL_LABEL[relOf(k)]}
                  measures={[{ key: "245", label: "Camera 245", color: camColor("245") }, { key: "246", label: "Camera 246", color: camColor("246"), shape: "square" }]}
                  rows={keys.map((k) => ({ id: k, label: mark(k), values: { "245": get(k, "245", "within_day_R2") * 100, "246": get(k, "246", "within_day_R2") * 100 } }))} />
              </Frame>
              </>}
              {tab === "noise" && <>
            <div className="filters">
              <Seg label="Reliability" value={rel} onChange={setRel} options={[{ value: "all", label: "All indices" }, { value: "trusted", label: "Trusted" }, { value: "care", label: "Use with care" }, { value: "unreliable", label: "Unreliable" }]} />
            </div>
              <Frame title="Day-to-day noise removed" subtitle="Reduction in the scatter of the daily scene median around its 7-day rolling median" prov="result" source="elevation_summary.csv">
                <DotPlot label="Noise reduction" format={pct} refValue={0} refLabel="no change" groupOf={(k) => REL_LABEL[relOf(k)]}
                  measures={[{ key: "245", label: "Camera 245", color: camColor("245") }, { key: "246", label: "Camera 246", color: camColor("246"), shape: "square" }]}
                  rows={keys.map((k) => ({ id: k, label: mark(k), values: { "245": get(k, "245", "noise_reduction_pct"), "246": get(k, "246", "noise_reduction_pct") } }))} />
              </Frame>
              </>}
            </div>
          </>
        );
      }}</Gate>
    </>
  );
}
