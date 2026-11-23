import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import type { Provenance } from "../lib/data";
import { download, toCSV } from "../lib/format";
import { reducedMotion } from "../lib/hooks";

// ---------------------------------------------------------------- icons (inline, 1.6px stroke)
const I = (d: ReactNode) => (p: { title?: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden={p.title ? undefined : true} role={p.title ? "img" : undefined}>
    {p.title && <title>{p.title}</title>}{d}
  </svg>
);
export const Icon = {
  leaf: I(<><path d="M5 19c0-8 5-13 15-14-1 10-6 15-14 15" /><path d="M5 19l8-8" /></>),
  overview: I(<><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="4" rx="1.5" /><rect x="13" y="10" width="7" height="10" rx="1.5" /><rect x="4" y="13" width="7" height="7" rx="1.5" /></>),
  experiment: I(<><circle cx="7" cy="9" r="3" /><circle cx="17" cy="9" r="3" /><circle cx="12" cy="16.5" r="3" /></>),
  data: I(<><ellipse cx="12" cy="6" rx="7" ry="2.5" /><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6" /><path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5" /></>),
  spectra: I(<><path d="M3 15c2 0 2.5-6 4.5-6S10 18 12 18s2.5-12 4.5-12S19 12 21 12" /></>),
  map: I(<><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M4 10h16M4 15h16M10 4v16M15 4v16" /></>),
  sunAngle: I(<><circle cx="12" cy="14" r="3.5" /><path d="M12 6V4M5.6 8.6 4.2 7.2M18.4 8.6l1.4-1.4M3 20h18" /></>),
  trend: I(<><path d="M4 18l5-6 4 3 7-8" /><path d="M15 7h5v5" /></>),
  book: I(<><path d="M5 5.5A1.5 1.5 0 0 1 6.5 4H19v14H6.5A1.5 1.5 0 0 0 5 19.5z" /><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19" /></>),
  wrench: I(<><path d="M14.5 4.5a4 4 0 0 0-5 5L4 15l5 5 5.5-5.5a4 4 0 0 0 5-5L17 12l-5-5z" /></>),
  chevronLeft: I(<path d="M14.5 6l-6 6 6 6" />),
  table: I(<><rect x="3.5" y="4.5" width="17" height="15" rx="2" /><path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10" /></>),
  chart: I(<><path d="M4 19.5h16" /><path d="M6 15l4-5 3 3 5-6" /></>),
  download: I(<><path d="M12 4v11" /><path d="M7.5 10.5L12 15l4.5-4.5" /><path d="M5 19.5h14" /></>),
  sun: I(<><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></>),
  moon: I(<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z" />),
  monitor: I(<><rect x="3" y="4.5" width="18" height="12" rx="2" /><path d="M8.5 20h7M12 16.5V20" /></>),
  menu: I(<path d="M4 7h16M4 12h16M4 17h16" />),
  play: I(<path d="M8 5.5v13l10.5-6.5z" />),
  pause: I(<path d="M8 5.5v13M16 5.5v13" />),
  reset: I(<><path d="M4.5 12a7.5 7.5 0 107.5-7.5H8" /><path d="M10.5 1.5L7.5 4.5l3 3" /></>),
  check: I(<path d="M5 12.5l4.5 4.5L19 7.5" />),
  minus: I(<path d="M6 12h12" />),
  x: I(<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />),
  external: I(<><path d="M14 4.5h5.5V10" /><path d="M19.5 4.5L11 13" /><path d="M18 14.5v4a1.5 1.5 0 01-1.5 1.5h-11A1.5 1.5 0 014 18.5v-11A1.5 1.5 0 015.5 6H10" /></>),
  github: I(<path d="M9 19c-4.5 1.4-4.5-2.2-6.3-2.7M15 21.5v-3.4a3 3 0 00-.8-2.3c2.8-.3 5.7-1.4 5.7-6.2a4.8 4.8 0 00-1.3-3.3 4.5 4.5 0 00-.1-3.3s-1.1-.3-3.5 1.3a12 12 0 00-6.3 0C6.3 1.7 5.2 2 5.2 2a4.5 4.5 0 00-.1 3.3 4.8 4.8 0 00-1.3 3.3c0 4.8 2.9 5.9 5.7 6.2a3 3 0 00-.8 2.3v3.4" />),
  search: I(<><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></>),
  cloud: I(<path d="M7 18.5h10a4 4 0 00.6-7.95A5.5 5.5 0 007.1 9.6 4.5 4.5 0 007 18.5z" />),
  drop: I(<path d="M12 3.5c3.5 4.4 6 7.8 6 10.6a6 6 0 01-12 0c0-2.8 2.5-6.2 6-10.6z" />),
  flame: I(<path d="M12 21c-3.6 0-6-2.4-6-5.6 0-3.4 2.6-5.1 3.6-8.4 1 1.6 1.6 2.6 1.6 4 1.4-.8 2.4-2.4 2.6-4.9 2.4 2 4.2 5 4.2 8.6 0 3.6-2.4 6.3-6 6.3z" />),
  flask: I(<><path d="M9.5 3.5h5M10 3.5v6L5 18.5a1.5 1.5 0 001.3 2h11.4a1.5 1.5 0 001.3-2L14 9.5v-6" /><path d="M7.2 15h9.6" /></>),
  compare: I(<><path d="M7 4v16M17 4v16" /><path d="M3.5 8.5L7 5l3.5 3.5M13.5 15.5L17 19l3.5-3.5" /></>),
  network: I(<><circle cx="5.5" cy="7" r="2" /><circle cx="5.5" cy="17" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="18.5" cy="7" r="2" /><circle cx="18.5" cy="17" r="2" /><path d="M7.3 7.9l3 3M7.3 16.1l3-3M13.7 11l3-3M13.7 13l3 3" /></>),
};

// ---------------------------------------------------------------- provenance
export const PROV_LABEL: Record<Provenance, string> = { result: "Pipeline result", sample: "Example frame", reference: "Reference", illustrative: "Illustrative" };
export const PROV_HELP: Record<Provenance, string> = {
  result: "Computed by the CanopyPulse pipeline from the full January-June 2026 dataset.",
  sample: "A single raw frame from the dataset, shown as recorded (demosaicked only). Used to look inside the data, not for any result.",
  reference: "Transcribed from the project's documents and literature tables.",
  illustrative: "A schematic to explain a concept; not data.",
};
export function Prov({ kind }: { kind: Provenance }) {
  return <span className={`prov ${kind}`} title={PROV_HELP[kind]}>{PROV_LABEL[kind]}</span>;
}

// ---------------------------------------------------------------- frame: title, provenance, chart/table toggle, CSV
export function Frame(props: {
  title: ReactNode; subtitle?: ReactNode; prov?: Provenance; source?: string; children: ReactNode; toolbar?: ReactNode; foot?: ReactNode;
  table?: { rows: Record<string, unknown>[]; columns?: { key: string; label: string; num?: boolean; fmt?: (v: unknown) => string }[]; file?: string };
  className?: string; id?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const t = props.table;
  return (
    <section className={`card ${props.className ?? ""}`} id={props.id} aria-label={typeof props.title === "string" ? props.title : undefined}>
      <div className="frame-head">
        <div className="frame-title">
          <h3>{props.title}</h3>
          {props.subtitle && <p>{props.subtitle}</p>}
        </div>
        <div className="frame-actions">
          {props.prov && <Prov kind={props.prov} />}
          {t && t.rows.length > 0 && (
            <>
              <button className="btn-ghost" aria-pressed={showTable} onClick={() => setShowTable((s) => !s)} title={showTable ? "Show chart" : "Show the data as a table"}>
                {showTable ? <Icon.chart /> : <Icon.table />}<span>{showTable ? "Chart" : "Table"}</span>
              </button>
              <button className="btn-ghost" onClick={() => download(t.file ?? "data.csv", toCSV(t.rows, t.columns?.map((c) => c.key)))} title="Download the data shown as CSV">
                <Icon.download /><span className="sr-only">Download CSV</span>
              </button>
            </>
          )}
        </div>
      </div>
      {props.toolbar && <div className="frame-toolbar">{props.toolbar}</div>}
      <div className="frame-body">{showTable && t ? <DataTable rows={t.rows} columns={t.columns} /> : props.children}</div>
      {(props.foot || props.source) && <div className="frame-foot">{props.foot}{props.foot && props.source ? ", " : ""}{props.source && <>Source: {props.source}</>}</div>}
    </section>
  );
}

export function DataTable({ rows, columns, max = 2000, flat, initial }: { rows: Record<string, unknown>[]; columns?: { key: string; label: string; num?: boolean; fmt?: (v: unknown) => string }[]; max?: number; flat?: boolean; initial?: number }) {
  const [more, setMore] = useState(false);
  const lim = initial && !more ? initial : max;
  type Col = { key: string; label: string; num?: boolean; fmt?: (v: unknown) => string };
  const cols: Col[] = columns ?? Object.keys(rows[0] ?? {}).map((k) => ({ key: k, label: k, num: typeof rows[0]?.[k] === "number" }));
  const [sort, setSort] = useState<{ k: string; dir: 1 | -1 } | null>(null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    return [...rows].sort((a, b) => {
      const x = a[sort.k] as number | string, y = b[sort.k] as number | string;
      if (x == null) return 1; if (y == null) return -1;
      return (x > y ? 1 : x < y ? -1 : 0) * sort.dir;
    });
  }, [rows, sort]);
  return (
    <div className={`table-wrap ${flat ? "flat" : ""}`}>
      <table className="data">
        <thead><tr>{cols.map((c) => (
          <th key={c.key} className={c.num ? "num" : ""} aria-sort={sort?.k === c.key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
            <button onClick={() => setSort((s) => (s?.k === c.key ? { k: c.key, dir: s.dir === 1 ? -1 : 1 } : { k: c.key, dir: 1 }))}>
              {c.label}{sort?.k === c.key ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
            </button>
          </th>))}</tr></thead>
        <tbody>{sorted.slice(0, lim).map((r, i) => (
          <tr key={i}>{cols.map((c) => <td key={c.key} className={c.num ? "num" : ""}>{c.fmt ? c.fmt(r[c.key]) : r[c.key] == null ? "-" : String(r[c.key])}</td>)}</tr>
        ))}</tbody>
      </table>
      {initial != null && sorted.length > initial && <button className="icon-btn" style={{ margin: "12px 0 0" }} onClick={() => setMore((m) => !m)}>{more ? "Show fewer rows" : `Show all ${Math.min(sorted.length, max)} rows`}</button>}
      {sorted.length > max && (more || !initial) && <p className="small muted" style={{ padding: 8 }}>Showing {max} of {sorted.length} rows; download the CSV for all of them.</p>}
    </div>
  );
}

// ---------------------------------------------------------------- controls
export function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => <button key={o.value} aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>)}
    </div>
  );
}
export function Select({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: { value: string; label: string; group?: string }[]; label: string }) {
  const groups = Array.from(new Set(options.map((o) => o.group ?? "")));
  return (
    <label className="ctl"><span>{label}</span>
      <select className="select" value={value} onChange={(e) => onChange(e.target.value)}>
        {groups.map((g) => g ? <optgroup key={g} label={g}>{options.filter((o) => o.group === g).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</optgroup>
          : options.filter((o) => !o.group).map((o) => <option key={o.value} value={o.value}>{o.label}</option>))}
      </select>
    </label>
  );
}
export const CamLabel = ({ c }: { c: string }) => <span className="camlabel"><span className="swatch" style={{ ["--c" as string]: c === "245" ? "var(--cam245)" : "var(--cam246)" }} />Camera {c}</span>;

export function Status({ kind, children }: { kind: "good" | "warn" | "bad" | "neutral"; children: ReactNode }) {
  const ic = kind === "good" ? <Icon.check /> : kind === "bad" ? <Icon.x /> : <Icon.minus />;
  return <span className={`badge ${kind === "neutral" ? "" : kind}`}>{ic}{children}</span>;
}

export function Loading({ what = "data" }: { what?: string }) {
  return <div className="chart-empty" role="status">Loading {what}...</div>;
}
export function ErrorBox({ error }: { error?: string }) {
  return <div className="chart-empty" role="alert">Could not load this view: {error}. If you are running locally, run tools/prepare_data.py first.</div>;
}

/** Count-up number. Animates once on mount,
 *  and renders the final value immediately when the user prefers reduced motion. */
export function CountUp({ to, format = (v: number) => Math.round(v).toLocaleString("en-GB"), duration = 900 }: { to: number; format?: (v: number) => string; duration?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [v, setV] = useState(reducedMotion() ? to : 0);
  useEffect(() => {
    if (reducedMotion()) { setV(to); return; }
    const el = ref.current; if (!el) return;
    // Animate once on mount, so the final value is always reached even if the figure is never scrolled into view.
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => { const p = Math.min(1, (t - t0) / duration); setV(to * (1 - Math.pow(1 - p, 3))); if (p < 1) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to, duration]);
  return <span ref={ref} aria-label={format(to)}>{format(v)}</span>;
}

export function SectionTitle({ title, sub }: { title: string; sub?: ReactNode }) {
  return <div className="section-title"><h2>{title}</h2>{sub && <p>{sub}</p>}</div>;
}
export function PageHead({ title, lede, children }: { title: string; lede?: ReactNode; children?: ReactNode }) {
  return <header className="page-head"><h1 tabIndex={-1}>{title}</h1>{lede && <p className="lede">{lede}</p>}{children}</header>;
}

/** Sub-sections of a page. Keeps one topic on screen at a time; the active tab lives in the URL (?tab=). */
export function Tabs({ tabs, value, onChange, label }: { tabs: { id: string; label: string; hint?: string }[]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={t.id === value} className="tab" onClick={() => onChange(t.id)}>
          <span>{t.label}</span>{t.hint && <small>{t.hint}</small>}
        </button>
      ))}
    </div>
  );
}

/** Three to four headline numbers at the top of a page, each with one plain sentence. */
export function Takeaways({ items }: { items: { value: ReactNode; label: string; note?: ReactNode; tone?: "good" | "warn" | "bad" }[] }) {
  return (
    <section className="takeaways" aria-label="Key points">
      {items.map((it, i) => (
        <div className={`takeaway ${it.tone ?? ""}`} key={i}>
          <span className="t-label">{it.label}</span>
          <span className="t-value">{it.value}</span>
          {it.note && <span className="t-note">{it.note}</span>}
        </div>
      ))}
    </section>
  );
}
