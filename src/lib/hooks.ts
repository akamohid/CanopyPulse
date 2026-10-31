import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

// Hash routing works on GitHub Pages without server rewrites: #/indices?k=NDRE
export function useRoute(): { path: string; params: URLSearchParams; go: (path: string, params?: Record<string, string>) => void } {
  const read = () => {
    const h = window.location.hash.replace(/^#/, "") || "/";
    const [path, q] = h.split("?");
    return { path: path || "/", params: new URLSearchParams(q || "") };
  };
  const [r, setR] = useState(read);
  useEffect(() => {
    const on = () => setR(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((path: string, params?: Record<string, string>) => {
    const q = params ? new URLSearchParams(params).toString() : "";
    window.location.hash = path + (q ? `?${q}` : "");
  }, []);
  return { ...r, go };
}

/** Keep a page-level control in the URL so views can be shared and survive reloads. */
export function useParam(name: string, fallback: string): [string, (v: string) => void] {
  const get = () => new URLSearchParams((window.location.hash.split("?")[1]) || "").get(name) ?? fallback;
  const [v, setV] = useState(get);
  useEffect(() => {
    const on = () => setV(get());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, fallback]);
  const set = useCallback((nv: string) => {
    const [path, q] = window.location.hash.replace(/^#/, "").split("?");
    const p = new URLSearchParams(q || "");
    if (nv === fallback) p.delete(name); else p.set(name, nv);
    const s = p.toString();
    history.replaceState(null, "", `#${path || "/"}${s ? `?${s}` : ""}`);
    setV(nv);
  }, [name, fallback]);
  return [v, set];
}

export type ThemePref = "light" | "dark" | "system";
export function useTheme(): [ThemePref, (t: ThemePref) => void, "light" | "dark"] {
  const read = (): ThemePref => { try { const t = localStorage.getItem("cp-theme"); return t === "light" || t === "dark" ? t : "system"; } catch { return "system"; } };
  const [pref, setPref] = useState<ThemePref>(read);
  const mq = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const [sysDark, setSysDark] = useState(!!mq?.matches);
  useEffect(() => {
    if (!mq) return;
    const on = () => setSysDark(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [mq]);
  const set = useCallback((t: ThemePref) => {
    setPref(t);
    try { if (t === "system") localStorage.removeItem("cp-theme"); else localStorage.setItem("cp-theme", t); } catch { /* storage may be blocked */ }
    if (t === "system") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
    window.dispatchEvent(new Event("cp-theme"));
  }, []);
  const resolved = pref === "system" ? (sysDark ? "dark" : "light") : pref;
  return [pref, set, resolved];
}

/** Re-render charts when the theme changes (they read CSS variables). */
export function useThemeVersion(): number {
  const [n, setN] = useState(0);
  useEffect(() => {
    const bump = () => setN((x) => x + 1);
    window.addEventListener("cp-theme", bump);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", bump);
    return () => { window.removeEventListener("cp-theme", bump); mq.removeEventListener("change", bump); };
  }, []);
  return n;
}

export function useSize<T extends HTMLElement>(): [RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver((e) => { const nw = Math.round(e[0].contentRect.width); setW((o) => (Math.abs(o - nw) > 1 ? nw : o)); });
    ro.observe(el);
    setW(Math.round(el.getBoundingClientRect().width));
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export const reducedMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
