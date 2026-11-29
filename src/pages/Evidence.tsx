import { useMemo, useState } from "react";
import { Frame, Icon, PageHead, Seg, Select, Status, Tabs } from "../components/ui";
import { useData } from "../lib/data";
import { useParam } from "../lib/hooks";
import { Gate, useAll } from "./shared";

interface Lit { group: string; domain: string; title: string; detail: string; url: string | null; year: number | null }
interface GT { section: string; item: string; why: string; source: string; status: string }

const GT_KIND: Record<string, { kind: "good" | "warn" | "bad" | "neutral"; label: string }> = {
  confirmed: { kind: "good", label: "Confirmed" },
  partly: { kind: "warn", label: "Partly available" },
  "to confirm": { kind: "warn", label: "To confirm" },
  "not confirmed": { kind: "bad", label: "Not confirmed" },
  internal: { kind: "neutral", label: "Internal to the project" },
};

interface Field { k: string; v: string }
interface Stage { n: number; title: string; status: "run" | "partial" | "planned" | "not used" | "other"; fields: Field[] }
interface LitReview { stages: Stage[] }

export function EvidencePage() {
  const { data, error } = useAll<{ lit: Lit[]; gt: GT[] }>({ lit: "literature.json", gt: "groundtruth.json" });
  const rv = useData<LitReview>("litreview.json");
  const [tab, setTab] = useParam("tab", "library");
  return (
    <>
      <PageHead title="Literature & ground truth" lede="The published work the index choices rest on, the field data the project still needs from BIFoR, and how each step of the pipeline compares with the methods used in the literature." />
      <Gate error={error} ready={!!data} what="references">{() => (
        <>
          <Tabs label="Literature views" value={tab} onChange={setTab} tabs={[
            { id: "library", label: "Study library" },
            { id: "ground", label: "Ground truth" },
            { id: "methods", label: "Methods in the literature" },
          ]} />
          <div className="tabpanel" key={tab}>
            {tab === "library" && <Literature rows={data!.lit} />}
            {tab === "ground" && <GroundTruth rows={data!.gt} />}
            {tab === "methods" && (rv.data ? <Methods rv={rv.data} /> : <Missing />)}
          </div>
        </>
      )}</Gate>
    </>
  );
}

function Missing() {
  return <div className="chart-empty" style={{ minHeight: 140 }}>The literature review was not found when the data were built (reference-docs/*Literature_Review*.docx).</div>;
}

const STAGE_STATUS: Record<Stage["status"], { kind: "good" | "warn" | "bad" | "neutral"; label: string }> = {
  run: { kind: "good", label: "Run on the real data" }, partial: { kind: "warn", label: "Partly done" }, planned: { kind: "warn", label: "Planned" }, "not used": { kind: "neutral", label: "Considered, not used" }, other: { kind: "neutral", label: "See notes" },
};

function Methods({ rv }: { rv: LitReview }) {
  const [open, setOpen] = useState<number>(rv.stages[0]?.n ?? 1);
  const st = rv.stages.find((x) => x.n === open) ?? rv.stages[0];
  const did = st.fields.find((f) => f.k.startsWith("What we did"));
  const others = st.fields.filter((f) => f !== did);
  return (
    <div className="stack">
      <p className="small muted" style={{ maxWidth: "80ch" }}>Every canopy hyperspectral pipeline goes through roughly the same stages. Pick a stage to see what it does, the options used in the literature, their benefits and drawbacks, and what this project did.</p>
      <div className="stage-rail" role="tablist" aria-label="Pipeline stages">
        {rv.stages.map((x) => (
          <button key={x.n} role="tab" aria-selected={x.n === open} className={`stage-pill ${x.status.replace(" ", "-")}`} onClick={() => setOpen(x.n)}>
            <span className="num">{x.n}</span><span className="lbl">{x.title.replace(/\s*\(.*\)$/, "")}</span>
          </button>
        ))}
      </div>
      <section className="card stage-detail" aria-label={st.title}>
        <div className="stage-detail-head">
          <div><span className="eyebrow">Stage {st.n} of {rv.stages.length}</span><h3>{st.title}</h3></div>
          <Status kind={STAGE_STATUS[st.status].kind}>{STAGE_STATUS[st.status].label}</Status>
        </div>
        {did && <div className="stage-did"><b>What we did.</b> {did.v.replace(/^(Run|Planned)\s*[,:]\s*/, "").replace(/^./, (c) => c.toUpperCase())}</div>}
        <div className="stage-cols">
          {others.map((f) => (
            <div key={f.k} className={`stage-field ${/drawback/i.test(f.k) ? "minus" : /benefit/i.test(f.k) ? "plus" : ""}`}>
              <h5>{f.k}</h5><p>{f.v}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function GroundTruth({ rows }: { rows: GT[] }) {
  const [status, setStatus] = useState("all");
  const sections = Array.from(new Set(rows.map((r) => r.section)));
  const counts = Object.keys(GT_KIND).map((k) => ({ k, n: rows.filter((r) => r.status === k).length })).filter((c) => c.n > 0);
  const shown = rows.filter((r) => status === "all" || r.status === status);
  return (
    <Frame title="Ground-truth requests" subtitle={`${rows.length} items needed to validate and calibrate the analysis, with their availability as assessed against BIFoR's published sources`}
      prov="reference" source="BIFoR_Ground_Truth.docx" table={{ rows: rows as unknown as Record<string, unknown>[], file: "ground_truth_requests.csv" }}
      toolbar={<Seg label="Status" value={status} onChange={setStatus} options={[{ value: "all", label: `All (${rows.length})` }, ...counts.map((c) => ({ value: c.k, label: `${GT_KIND[c.k].label} (${c.n})` }))]} />}>
      <div className="gt">
        {sections.map((s) => {
          const items = shown.filter((r) => r.section === s);
          if (!items.length) return null;
          return (
            <div key={s} className="gt-section">
              <h4>{s.replace(/^\d+(\.\d+)?\.?\s*/, "")}</h4>
              {items.map((r) => (
                <details key={r.item} className="gt-item">
                  <summary><span className="gt-name">{r.item}</span><Status kind={GT_KIND[r.status]?.kind ?? "neutral"}>{GT_KIND[r.status]?.label ?? r.status}</Status></summary>
                  <dl className="kv small"><dt>Why it matters</dt><dd>{r.why}</dd><dt>What is known</dt><dd>{r.source || "-"}</dd></dl>
                </details>
              ))}
            </div>
          );
        })}
      </div>
    </Frame>
  );
}

function Literature({ rows }: { rows: Lit[] }) {
  const groups = Array.from(new Set(rows.map((r) => r.group)));
  const [group, setGroup] = useState("all");
  const [domain, setDomain] = useState("all");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"year" | "title">("year");
  const [all, setAll] = useState(false);
  const domains = useMemo(() => Array.from(new Set(rows.filter((r) => group === "all" || r.group === group).map((r) => r.domain))).sort(), [rows, group]);
  const shown = rows.filter((r) => (group === "all" || r.group === group) && (domain === "all" || r.domain === domain)
    && (!q || `${r.title} ${r.detail} ${r.domain}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => (sort === "year" ? (b.year ?? 0) - (a.year ?? 0) : a.title.localeCompare(b.title)));
  return (
    <Frame title="Studies" subtitle={`${shown.length} of ${rows.length} shown`} prov="reference" source="remote_sensing_literature.pdf, vegetation_literature_review.pdf, BIFoR_FYP_Verified_Relevance.pdf"
      table={{ rows: shown as unknown as Record<string, unknown>[], file: "literature.csv" }}
      toolbar={<>
        <Seg label="Collection" value={group} onChange={(g) => { setGroup(g); setDomain("all"); }} options={[{ value: "all", label: "All" }, ...groups.map((g) => ({ value: g, label: g }))]} />
        <Select label="Topic" value={domain} onChange={setDomain} options={[{ value: "all", label: "All topics" }, ...domains.map((d) => ({ value: d, label: d }))]} />
        <div className="search inline"><Icon.search /><input className="input" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search studies" /></div>
        <Seg label="Sort" value={sort} onChange={setSort} options={[{ value: "year", label: "Newest" }, { value: "title", label: "A-Z" }]} />
      </>}>
      <ol className="lit">
        {(all ? shown : shown.slice(0, 15)).map((r, i) => (
          <li key={i}>
            <div className="lit-meta"><span>{r.year ?? "n.d."}</span><span>{r.domain}</span></div>
            <div className="lit-title">{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.title} <Icon.external /></a> : r.title}</div>
            <p className="small muted">{r.detail}</p>
          </li>
        ))}
        {shown.length === 0 && <li className="small muted">No study matches.</li>}
      </ol>
      {shown.length > 15 && <button className="icon-btn" style={{ marginTop: 8 }} onClick={() => setAll((a) => !a)}>{all ? "Show fewer" : `Show all ${shown.length}`}</button>}
    </Frame>
  );
}
