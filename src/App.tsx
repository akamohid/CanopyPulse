import { useEffect, useRef, useState, type ComponentType, type ReactNode, type RefObject } from "react";
import { Icon } from "./components/ui";
import { reducedMotion, useRoute, useTheme, type ThemePref } from "./lib/hooks";
import { PROJECT } from "./lib/project";
import { OverviewPage } from "./pages/Overview";
import { ExperimentPage } from "./pages/Experiment";
import { DataQCPage } from "./pages/DataQC";
import { SpectraPage } from "./pages/Spectra";
import { IndicesPage } from "./pages/Indices";
import { SpatialPage } from "./pages/Spatial";
import { IlluminationPage } from "./pages/Illumination";
import { ModelsPage } from "./pages/Models";
import { EvidencePage } from "./pages/Evidence";
import { MethodsPage } from "./pages/Methods";
import { MultimodalPage, StressPage, TraitsPage, WeatherAdjustPage, WeatherPage } from "./pages/Bifor";

interface Route { path: string; label: string; group: string; icon: (p: { title?: string }) => ReactNode; page: ComponentType }

// The order here is the reading order: project basics first, then data, then analysis, then context.
export const ROUTES: Route[] = [
  { path: "/", label: "Overview", group: "Project", icon: Icon.overview, page: OverviewPage },
  { path: "/experiment", label: "Experiment & sensor", group: "Project", icon: Icon.experiment, page: ExperimentPage },
  { path: "/data", label: "Data & quality", group: "Data", icon: Icon.data, page: DataQCPage },
  { path: "/spectra", label: "Spectral explorer", group: "Data", icon: Icon.spectra, page: SpectraPage },
  { path: "/indices", label: "Vegetation indices", group: "Analysis", icon: Icon.leaf, page: IndicesPage },
  { path: "/spatial", label: "Spatial & phenology", group: "Analysis", icon: Icon.map, page: SpatialPage },
  { path: "/illumination", label: "Illumination", group: "Analysis", icon: Icon.sunAngle, page: IlluminationPage },
  { path: "/weather-adjusted", label: "Weather-adjusted indices", group: "Analysis", icon: Icon.cloud, page: WeatherAdjustPage },
  { path: "/models", label: "Forecasting", group: "Analysis", icon: Icon.trend, page: ModelsPage },
  { path: "/multimodal", label: "Multimodal models", group: "Analysis", icon: Icon.network, page: MultimodalPage },
  { path: "/weather", label: "Weather, soil & water", group: "Site & ground truth", icon: Icon.cloud, page: WeatherPage },
  { path: "/stress", label: "Dry-spell stress", group: "Site & ground truth", icon: Icon.flame, page: StressPage },
  { path: "/traits", label: "eCO2 vs aCO2", group: "Site & ground truth", icon: Icon.flask, page: TraitsPage },
  { path: "/evidence", label: "Literature & ground truth", group: "Context", icon: Icon.book, page: EvidencePage },
  { path: "/methods", label: "Methods & data", group: "Context", icon: Icon.wrench, page: MethodsPage },
];

function ThemeSwitch() {
  const [pref, setPref] = useTheme();
  const opts: { v: ThemePref; label: string; icon: ReactNode }[] = [
    { v: "light", label: "Light", icon: <Icon.sun /> }, { v: "dark", label: "Dark", icon: <Icon.moon /> }, { v: "system", label: "System", icon: <Icon.monitor /> },
  ];
  return (
    <div className="seg theme-seg" role="group" aria-label="Colour theme">
      {opts.map((o) => <button key={o.v} aria-pressed={pref === o.v} onClick={() => setPref(o.v)} title={`${o.label} theme`}>{o.icon}<span className="sr-only">{o.label}</span></button>)}
    </div>
  );
}

function readCollapsed() { try { return localStorage.getItem("cp-nav") === "mini"; } catch { return false; } }

/** Cards and frames rise into place the first time they scroll into view (skipped under reduced motion). */
function useReveal(root: RefObject<HTMLElement | null>, key: string) {
  useEffect(() => {
    const el = root.current;
    if (!el || reducedMotion() || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), { rootMargin: "0px 0px -6% 0px" });
    const seen = new WeakSet<Element>();
    const scan = () => {
      let i = 0;
      el.querySelectorAll(".card, .stat-row, .callout").forEach((n) => {
        if (seen.has(n)) return; seen.add(n);
        const r = n.getBoundingClientRect();
        if (r.top < window.innerHeight) { (n as HTMLElement).style.setProperty("--d", `${Math.min(i++, 6) * 50}ms`); }
        n.classList.add("reveal"); io.observe(n);
      });
    };
    scan();
    const mo = new MutationObserver(scan);
    mo.observe(el, { childList: true, subtree: true });
    return () => { io.disconnect(); mo.disconnect(); };
  }, [root, key]);
}

export function App() {
  const { path } = useRoute();
  const [navOpen, setNavOpen] = useState(false);
  const [mini, setMini] = useState(readCollapsed);
  const mainRef = useRef<HTMLElement>(null);
  // pages merged in v1.4: old links still land on the right tab
  const MOVED: Record<string, string> = { "/water": "/weather?tab=water", "/contrast": "/traits?view=contrast" };
  useEffect(() => { if (MOVED[path]) window.location.replace(`#${MOVED[path]}`); }, [path]);
  const route = ROUTES.find((r) => r.path === (MOVED[path]?.split("?")[0] ?? path)) ?? null;
  const idx = route ? ROUTES.indexOf(route) : -1;
  useReveal(mainRef, path);

  useEffect(() => {
    setNavOpen(false);
    window.scrollTo({ top: 0 });
    document.title = route ? `${route.label}, CanopyPulse` : "Not found, CanopyPulse";
    requestAnimationFrame(() => mainRef.current?.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true }));
  }, [path, route]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setNavOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const toggleMini = () => setMini((m) => {
    try { localStorage.setItem("cp-nav", m ? "full" : "mini"); } catch { /* storage unavailable */ }
    // charts measure their container; tell them once the width transition ends
    setTimeout(() => window.dispatchEvent(new Event("resize")), 320);
    return !m;
  });

  const groups = Array.from(new Set(ROUTES.map((r) => r.group)));
  const Page = route?.page;
  const prev = idx > 0 ? ROUTES[idx - 1] : null, next = idx >= 0 && idx < ROUTES.length - 1 ? ROUTES[idx + 1] : null;

  return (
    <div className={`shell ${navOpen ? "nav-open" : ""} ${mini ? "collapsed" : ""}`}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); mainRef.current?.querySelector<HTMLElement>("h1")?.focus(); }}>Skip to content</a>
      <aside className="sidebar" aria-label="Sections">
        <a className="brand" href="#/" title={PROJECT.title}>
          <span className="brand-mark" aria-hidden="true"><Icon.leaf /></span>
          <span className="brand-text"><span className="brand-name">CanopyPulse</span><span className="brand-sub">{PROJECT.short}</span></span>
        </a>
        <nav className="nav">
          {groups.map((g) => (
            <div key={g}>
              <div className="nav-group-title">{g}</div>
              {ROUTES.filter((r) => r.group === g).map((r) => (
                <a key={r.path} href={`#${r.path}`} aria-current={r.path === path ? "page" : undefined} title={mini ? r.label : undefined}>
                  <r.icon /><span className="nav-label">{r.label}</span>
                </a>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span>1 Jan to 3 Jun 2026</span>
          <span>245: A5, aCO₂ · 246: A6, eCO₂</span>
        </div>
        <button className="collapse-btn" onClick={toggleMini} aria-label={mini ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!mini}>
          <Icon.chevronLeft /><span>Collapse</span>
        </button>
      </aside>
      <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />
      <div className="main">
        <header className="topbar">
          <button className="icon-btn menu-btn" onClick={() => setNavOpen((o) => !o)} aria-label="Open navigation" aria-expanded={navOpen}><Icon.menu /></button>
          <div className="crumbs">{route ? <>{route.group} / <b>{route.label}</b></> : <b>Not found</b>}</div>
          <span className="topbar-title">{route?.label}</span>
          <div className="spacer" />
          <ThemeSwitch />
        </header>
        <main className="page" id="main" ref={mainRef}>
          {Page ? <Page key={path} /> : (
            <div className="page-head"><h1 tabIndex={-1}>Page not found</h1><p className="lede">There is no section at '{path}'. <a href="#/">Go to the overview</a>.</p></div>
          )}
          {route && (
            <nav className="pager" aria-label="Previous and next section">
              {prev ? <a href={`#${prev.path}`}><span className="small muted">Previous</span><b>{prev.label}</b></a> : <span />}
              {next ? <a href={`#${next.path}`} className="next"><span className="small muted">Next</span><b>{next.label}</b></a> : <span />}
            </nav>
          )}
        </main>
      </div>
    </div>
  );
}
