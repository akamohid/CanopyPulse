import * as d3 from "d3";

export const fmtInt = d3.format(",");
export const fmtPct = (v: number | null | undefined, digits = 0) => (v == null ? "-" : `${(v * 100).toFixed(digits)}%`);
export const fmtNum = (v: number | null | undefined, digits = 3) => {
  if (v == null || !Number.isFinite(v)) return "-";
  const a = Math.abs(v);
  if (a !== 0 && (a < 0.001 || a >= 1e5)) return d3.format(".3~e")(v);
  return d3.format(`.${digits}~f`)(v).replace("-", "-");
};
export const fmtSigned = (v: number | null | undefined, digits = 2) => (v == null ? "-" : `${v > 0 ? "+" : v < 0 ? "-" : ""}${Math.abs(v).toFixed(digits)}`);
export const parseDay = d3.utcParse("%Y-%m-%d");
export const fmtDay = d3.utcFormat("%-d %b");
export const fmtDayLong = d3.utcFormat("%-d %b %Y");
export const fmtMonth = d3.utcFormat("%b");
export const dayOfYearToDate = (doy: number) => new Date(Date.UTC(2026, 0, doy));

export function toCSV(rows: Record<string, unknown>[], columns?: string[]): string {
  if (!rows.length) return "";
  const cols = columns ?? Object.keys(rows[0]);
  const esc = (v: unknown) => {
    if (v == null) return "";
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

export function download(name: string, text: string, type = "text/csv") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
