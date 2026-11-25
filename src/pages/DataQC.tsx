import { useMemo, useState } from "react";
import { CamLabel, DataTable, Frame, PageHead, SectionTitle, Seg, Status, Takeaways } from "../components/ui";
import { BarChart } from "../charts/BarChart";
import { CalendarHeatmap } from "../charts/CalendarHeatmap";
import { Legend, LineChart } from "../charts/LineChart";
import { camColor, InventorySummary } from "../lib/data";
import { fmtDay, fmtInt, fmtMonth } from "../lib/format";
import { dateOf, Gate, useAll } from "./shared";

interface MonthRow { camera: string; month: string; image_type: string; frames: number; dark: number; saturated: number; not_mosaic: number; usable: number }
interface DayRow { camera: string; day: string; frames: number; usable: number; window_usable: number; first_light_h: number; last_light_h: number; daylight_h: number; win_brightness: number; win_frac_saturated: number; max_gap_min: number; sources: string }
interface Shift { camera: string; day: string; dx: number; dy: number; response: number; reliable: boolean; source: string }
interface QC { check_8bit: { camera: string; ext: string; month: string; timestamp: string; correlation: number; spread: number; verdict: string }[]; verify_cubes: { pairs: number; identical: number } }

const CAT = [
  { key: "usable", label: "Usable", color: "var(--cat-1)" },
  { key: "dark", label: "Too dark (night, dusk)", color: "var(--cat-2)" },
  { key: "saturated", label: "Saturated", color: "var(--cat-3)" },
  { key: "not_mosaic", label: "Not a mosaic", color: "var(--cat-4)" },
] as const;

export function DataQCPage() {
  const { data, error } = useAll<{ inv: { monthly: MonthRow[]; summary: InventorySummary }; daily: DayRow[]; shift: Shift[]; qc: QC }>({
    inv: "inventory.json", daily: "daily.json", shift: "camera_shift.json", qc: "qc_checks.json",
  });
  const [cam, setCam] = useState("245");
  const [metric, setMetric] = useState<"window_usable" | "usable" | "daylight_h">("window_usable");
  return (
    <>
      <PageHead title="Data & quality" lede="How 38,997 image files became 20,778 usable frames: what was read, what was excluded and why, and the checks that justify the conversions." />
      <Gate error={error} ready={!!data} what="inventory">{() => {
        const { inv, daily, shift, qc } = data!;
        const s = inv.summary;
        const months = Array.from(new Set(inv.monthly.map((m) => m.month))).sort();
        const agg = (c: string, k: keyof MonthRow) => months.map((mo) => inv.monthly.filter((r) => r.camera === c && r.month === mo).reduce((a, r) => a + (r[k] as number), 0));
        const barSeries = CAT.map((c) => ({ id: c.key, label: c.label, color: c.color, values: agg(cam, c.key) }));
        const monthRows = months.map((mo, i) => ({ month: mo, camera: cam, ...Object.fromEntries(CAT.map((c) => [c.key, barSeries.find((b) => b.id === c.key)!.values[i]])), types: inv.monthly.filter((r) => r.camera === cam && r.month === mo).map((r) => r.image_type).join(" + ") }));
        return (
          <>
            <Takeaways items={[
              { label: "Image files read", value: fmtInt(s.files_total), note: `${fmtInt(s.by_type.mosaic)} 10-bit and ${fmtInt(s.by_type.mosaic8)} 8-bit mosaics; ${s.files_unreadable} unreadable file left out.` },
              { label: "Usable frames", value: fmtInt(s.usable_total), note: `${((s.usable_total / s.files_total) * 100).toFixed(0)} % of all files. Most of the rest are night frames.` },
              { label: "Days with data", value: `${Math.max(...Object.values(s.days_with_data))} of ${s.calendar_days}`, note: `Missing: ${s.missing_days.map((d) => fmtDay(dateOf(d))).join(" and ")}.` },
            ]} />

            <SectionTitle title="Frames by month" sub="Each file is classified by its content, not its name" />
            <div className="grid g-side">
              <Frame title="Frame classification" subtitle={`Camera ${cam}, frames per month`} prov="result" source="inventory_v2.csv"
                toolbar={<Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />}
                table={{ rows: monthRows, file: `inventory_monthly_${cam}.csv` }}>
                <BarChart categories={months.map((m) => fmtMonth(dateOf(m + "-01")))} series={barSeries} height={260} />
                <Legend items={CAT.map((c) => ({ label: c.label, color: c.color, box: true }))} />
                <p className="small muted">June contains 1-3 June only.</p>
              </Frame>
              <section className="card card-pad" aria-label="Checks">
                <h3 className="h3">Checks behind the conversions</h3>
                <div className="ledger flat">
                  <div className="ledger-row"><div><div>8-bit detection</div><div className="d">{qc.check_8bit.filter((r) => r.verdict.startsWith("8-bit")).length} of {qc.check_8bit.length} sampled pre-10 March frames show the 5 x 5 mosaic pattern at 8 bits; scaled x4 to 10-bit</div></div><Status kind="good">Pass</Status></div>
                  <div className="ledger-row"><div><div>Raw vs cube files</div><div className="d">{qc.verify_cubes.identical} of {qc.verify_cubes.pairs} pairs identical, so the cube files (about 60 GB) are redundant</div></div><Status kind="good">Pass</Status></div>
                  <div className="ledger-row"><div><div>Camera stability</div><div className="d">245 moved about 1-2 px between Jan-Mar and April; 246 under 1 px. Tile masks follow the measured shift</div></div><Status kind="warn">Corrected</Status></div>
                  <div className="ledger-row"><div><div>Unreadable file</div><div className="d">{s.unreadable[0]?.file}: empty image array</div></div><Status kind="bad">Excluded</Status></div>
                </div>
              </section>
            </div>

            <SectionTitle title="Coverage by day" />
            <Frame title="Daily coverage calendar" subtitle="One cell per day, Monday at top; empty outlined cells have no data"
              prov="result" source="daily_summary.csv"
              toolbar={<Seg label="Measure" value={metric} onChange={setMetric} options={[{ value: "window_usable", label: "Frames 10-14 UTC" }, { value: "usable", label: "All usable frames" }, { value: "daylight_h", label: "Daylight hours" }]} />}
              table={{ rows: daily as unknown as Record<string, unknown>[], file: "daily_summary.csv" }}>
              <CalendarHeatmap start={dateOf("2026-01-01")} end={dateOf("2026-06-03")} label={metric === "daylight_h" ? "Hours of usable light" : "Frames"}
                format={(v) => (metric === "daylight_h" ? v.toFixed(1) : String(Math.round(v)))}
                rows={["245", "246"].map((c) => ({ id: c, label: `Cam ${c}`, values: new Map(daily.filter((d) => d.camera === c).map((d) => [d.day, d[metric]])) }))}
                extra={(c, d) => { const r = daily.find((x) => x.camera === c && x.day === d); return r ? <div className="small muted">{r.sources}, longest gap {r.max_gap_min.toFixed(0)} min</div> : null; }} />
            </Frame>

            <div className="grid g2" style={{ marginTop: 18 }}>
              <DaylightChart daily={daily} />
              <ShiftChart shift={shift} />
            </div>

            <SectionTitle title="8-bit check, frame by frame" />
            <Frame title="Mosaic-pattern test on early frames" subtitle="Correlation of each frame with the expected 5 x 5 mosaic structure" prov="result" source="check_8bit.csv">
              <DataTable rows={qc.check_8bit as unknown as Record<string, unknown>[]} columns={[
                { key: "camera", label: "Camera" }, { key: "timestamp", label: "Frame time (UTC)" }, { key: "ext", label: "Format" },
                { key: "correlation", label: "Pattern correlation", num: true, fmt: (v) => (v as number).toFixed(3) }, { key: "spread", label: "Spread", num: true, fmt: (v) => (v as number).toFixed(3) },
                { key: "verdict", label: "Verdict" }]} flat />
            </Frame>
          </>
        );
      }}</Gate>
    </>
  );
}

function DaylightChart({ daily }: { daily: DayRow[] }) {
  const dts = Array.from(new Set(daily.map((d) => d.day))).sort();
  const x = dts.map(dateOf);
  const get = (c: string, k: keyof DayRow) => dts.map((d) => (daily.find((r) => r.camera === c && r.day === d)?.[k] as number) ?? null);
  const series = ["245", "246"].flatMap((c) => [
    { id: c + "f", label: `First light, ${c}`, color: camColor(c), values: get(c, "first_light_h") },
    { id: c + "l", label: `Last light, ${c}`, color: camColor(c), values: get(c, "last_light_h"), dashed: true },
  ]);
  return (
    <Frame title="First and last usable frame of the day" subtitle="Hour of day, UTC" prov="result" source="daily_summary.csv">
      <LineChart x={x} series={series} height={240} format={(v) => `${Math.floor(v)}:${String(Math.round((v % 1) * 60)).padStart(2, "0")}`} presets={false} />
      <Legend items={[{ label: "Camera 245", color: camColor("245") }, { label: "Camera 246", color: camColor("246") }, { label: "Last light (dashed)", color: "var(--ink-3)", dashed: true }]} />
      <p className="small muted">3 June is a partial day: the data end at 06:17 UTC.</p>
    </Frame>
  );
}

function ShiftChart({ shift }: { shift: Shift[] }) {
  const [cam, setCam] = useState("245");
  const rows = useMemo(() => shift.filter((s) => s.camera === cam), [shift, cam]);
  const x = rows.map((r) => dateOf(r.day));
  return (
    <Frame title="Camera movement" subtitle="Daily midday-frame shift vs the 15 April reference, cube pixels" prov="result" source="camera_shift.csv"
      toolbar={<Seg label="Camera" value={cam} onChange={setCam} options={[{ value: "245", label: <CamLabel c="245" /> }, { value: "246", label: <CamLabel c="246" /> }]} />}
      table={{ rows: rows as unknown as Record<string, unknown>[], file: `camera_shift_${cam}.csv` }}>
      <LineChart x={x} height={240} zero presets={false} format={(v) => v.toFixed(1)}
        series={[{ id: "dx", label: "Horizontal shift (dx)", color: "var(--cat-1)", values: rows.map((r) => (r.reliable ? r.dx : null)) },
          { id: "dy", label: "Vertical shift (dy)", color: "var(--cat-2)", values: rows.map((r) => (r.reliable ? r.dy : null)), dashed: true }]} />
      <Legend items={[{ label: "dx", color: "var(--cat-1)" }, { label: "dy", color: "var(--cat-2)", dashed: true }]} />
      <p className="small muted">Days with low phase-correlation confidence are left blank ({shift.filter((s) => s.camera === cam && !s.reliable).length} for camera {cam}).</p>
    </Frame>
  );
}
