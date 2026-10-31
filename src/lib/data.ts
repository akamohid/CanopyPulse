// Data layer: every dataset is a static JSON file under ./data/ (relative to the page, so the app works at any base path,
// e.g. https://<user>.github.io/<repo>/). Files are produced by tools/prepare_data.py and listed in data/manifest.json.
// To plug in a new dataset: write it with prepare_data.py (or by hand in the same envelope) and read it with useData().
import { useEffect, useState } from "react";

export type Provenance = "result" | "sample" | "reference" | "illustrative";

export interface Envelope<T> {
  provenance: Provenance;
  source: string;
  note: string;
  generated: string;
  data: T;
}

const cache = new Map<string, Promise<unknown>>();

export function dataUrl(path: string): string {
  return new URL(path.startsWith("data/") || path.startsWith("sample/") || path.startsWith("img/") ? path : `data/${path}`, document.baseURI).toString();
}

export function fetchJSON<T>(path: string): Promise<Envelope<T>> {
  const url = dataUrl(path);
  if (!cache.has(url)) {
    cache.set(url, fetch(url).then((r) => {
      if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
      return r.json();
    }).then((j) => (j && typeof j === "object" && "data" in j && "provenance" in j ? j
      : { provenance: "result", source: path, note: "", generated: j?.generated ?? "", data: j })).catch((e) => { cache.delete(url); throw e; }));
  }
  return cache.get(url) as Promise<Envelope<T>>;
}

export function fetchBinary(path: string): Promise<ArrayBuffer> {
  const url = dataUrl(path);
  if (!cache.has(url)) cache.set(url, fetch(url).then((r) => { if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`); return r.arrayBuffer(); }));
  return cache.get(url) as Promise<ArrayBuffer>;
}

export interface Loaded<T> { env?: Envelope<T>; data?: T; error?: string; loading: boolean }

export function useData<T>(path: string | null): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ loading: !!path });
  useEffect(() => {
    if (!path) { setState({ loading: false }); return; }
    let live = true;
    setState((s) => ({ ...s, loading: true, error: undefined }));
    fetchJSON<T>(path).then((env) => live && setState({ env, data: env.data, loading: false }))
      .catch((e) => live && setState({ loading: false, error: String(e.message || e) }));
    return () => { live = false; };
  }, [path]);
  return state;
}

// ---------------------------------------------------------------- dataset shapes (mirror tools/prepare_data.py)
export interface IndexSeries { median: (number | null)[]; q25: (number | null)[]; q75: (number | null)[]; tile_ids: number[]; tiles: (number | null)[][]; within_day_sd?: (number | null)[] }
export interface IndexFile { name: string; days: string[]; cameras: Record<string, IndexSeries & { adj?: IndexSeries }> }
export interface CatalogEntry {
  key: string; label: string; full: string; uses: string[]; formula: string; reference: string; link: string | null;
  branches: string[]; reliability: "trusted" | "use with care" | "unreliable"; computed: boolean;
  literature_formula?: { name: string; formula: string; reference: string; url: string | null } | null;
}
export interface Catalog { branches: Record<string, string>; entries: CatalogEntry[] }
export interface Tile { id: number; cx: number; cy: number; row: number; col: number; good: boolean; coverage: number; retention: number; reason: string; pixels: number }
export interface TilesFile { grid: { width: number; height: number; tile: number }; tiles: Record<string, Tile[]> }
export interface InventorySummary {
  files_total: number; files_ok: number; files_unreadable: number; unreadable: { file: string; error: string }[];
  by_type: Record<string, number>; usable_by_camera: Record<string, number>; usable_total: number; days_with_data: Record<string, number>;
  calendar_days: number; missing_days: string[]; first: string; last: string; cadence_min: { camera: string; month: string; gap: number }[];
}
export interface Overview {
  inventory: InventorySummary; window_frames: number; indices: { name: string; adjusted: boolean }[]; index_rows: number;
  tiles_total: Record<string, number>; tiles_good: Record<string, number>; spectra_rows: number | null; scene_frames: Record<string, string>;
}
export const CAMERAS = ["245", "246"] as const;
export type Camera = (typeof CAMERAS)[number];
export const camColor = (c: string) => (c === "245" ? "var(--cam245)" : "var(--cam246)");
