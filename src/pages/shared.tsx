import { ReactNode, useEffect, useState } from "react";
import { Envelope, fetchJSON, IndexFile } from "../lib/data";
import { ErrorBox, Loading } from "../components/ui";

/** Load several datasets at once. Returns null data until all are loaded. */
export function useAll<T extends Record<string, unknown>>(paths: { [K in keyof T]: string }): { data: T | null; envs: { [K in keyof T]?: Envelope<T[K]> }; error?: string } {
  const key = JSON.stringify(paths);
  const [state, setState] = useState<{ data: T | null; envs: { [K in keyof T]?: Envelope<T[K]> }; error?: string }>({ data: null, envs: {} });
  useEffect(() => {
    let live = true;
    const entries = Object.entries(paths) as [keyof T & string, string][];
    Promise.all(entries.map(([, p]) => fetchJSON(p))).then((envs) => {
      if (!live) return;
      const data = {} as T, e = {} as { [K in keyof T]?: Envelope<T[K]> };
      entries.forEach(([k], i) => { (data as Record<string, unknown>)[k] = envs[i].data; (e as Record<string, unknown>)[k] = envs[i]; });
      setState({ data, envs: e });
    }).catch((err) => live && setState({ data: null, envs: {}, error: String(err.message || err) }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

export function Gate({ error, ready, children, what }: { error?: string; ready: boolean; children: () => ReactNode; what?: string }) {
  if (error) return <ErrorBox error={error} />;
  if (!ready) return <Loading what={what} />;
  return <>{children()}</>;
}

export const days = (f: { days: string[] }) => f.days.map((d) => new Date(d + "T00:00:00Z"));
export const dateOf = (s: string) => new Date(s + "T00:00:00Z");

/** Indices judged stable without calibration (the pipeline's original "trusted" set). */
export const TRUSTED = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5", "NIRv", "kNDVI"];
/** Denominator collapses or changes sign in relative units: computed and shown, flagged, never interpreted. */
export const UNRELIABLE = ["MTCI", "Maccioni", "IRECI", "S2REP", "REP_LE", "REP_extrap", "REDSI", "MRESRI", "TTVI"];
/** All 36 index columns: trusted first, then use-with-care, then unreliable. */
export const ALL = [...TRUSTED,
  "SR705", "VOG2", "NDI_704_665", "REAI", "Rededge_dr", "FCVI", "SCCCI", "R755", "R936", "NAOC", "ISI", "RVSI", "NDI45",
  ...UNRELIABLE];
export type Rel = "trusted" | "care" | "unreliable";
export const relOf = (k: string): Rel => (TRUSTED.includes(k) ? "trusted" : UNRELIABLE.includes(k) ? "unreliable" : "care");
export const REL_LABEL: Record<Rel, string> = { trusted: "Trusted", care: "Use with care", unreliable: "Unreliable (needs calibration)" };
/** Options for an index <Select>, grouped by reliability. */
export const indexOptions = (keys: string[] = ALL) => keys.map((k) => ({ value: k, label: k, group: REL_LABEL[relOf(k)] }));
/** Filter a key list by a reliability choice ("all" | Rel). */
export const byRel = (keys: string[], f: string) => (f === "all" ? keys : keys.filter((k) => relOf(k) === f));

export type { IndexFile };
