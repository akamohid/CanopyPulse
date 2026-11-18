import * as d3 from "d3";

/** Band centres of the 25-band camera (B00 .. B24), in nm. */
export const WL = [665, 678, 691, 704, 717, 730, 742, 755, 768, 781, 794, 807, 820, 833, 846, 859, 872, 885, 897, 910, 923, 936, 949, 962, 975];

export type Family = "chlorophyll" | "photosynthesis" | "structure" | "stress" | "water";
export type Reliability = "trusted" | "use with care" | "unreliable";

export const FAMILY_LABEL: Record<Family, string> = {
  chlorophyll: "Chlorophyll and nitrogen",
  photosynthesis: "Photosynthesis and greenness",
  structure: "Canopy structure",
  stress: "Stress",
  water: "Water",
};

/** Each family gets its own colour ramp, so an index image can be recognised by its colour at a glance.
 *  All are single-hue (or near single-hue) sequential ramps: light = low, dark = high. */
export const PALETTES: Record<string, { label: string; fn: (t: number) => string }> = {
  greens: { label: "Greens", fn: d3.interpolateGreens },
  ylgn: { label: "Yellow-green", fn: d3.interpolateYlGn },
  purples: { label: "Purples", fn: d3.interpolatePurples },
  orrd: { label: "Orange-red", fn: d3.interpolateOrRd },
  blues: { label: "Blues", fn: d3.interpolateBlues },
  viridis: { label: "Viridis", fn: d3.interpolateViridis },
  greys: { label: "Greys", fn: (t: number) => d3.interpolateGreys(1 - t) },
};
export const FAMILY_PALETTE: Record<Family, keyof typeof PALETTES> = {
  chlorophyll: "greens", photosynthesis: "ylgn", structure: "purples", stress: "orrd", water: "blues",
};

type Fn = (r: (nm: number) => number, b: Float64Array) => number;
const nd = (a: number, b: number) => (a - b) / (a + b);
const near = (nm: number) => { let k = 0; for (let i = 1; i < WL.length; i++) if (Math.abs(WL[i] - nm) < Math.abs(WL[k] - nm)) k = i; return k; };
// first derivative by central differences, as in the pipeline (used by REP_extrap)
const deriv = (b: Float64Array, nm: number) => { const i = near(nm); return (b[i + 1] - b[i - 1]) / (WL[i + 1] - WL[i - 1]); };
const reai = (b: Float64Array) => { let s = 0; for (let i = near(665); i < near(768); i++) s += (b[i + 1] - b[i]) / (WL[i + 1] - WL[i]); return s; };

/** Same formulas as compute_indices() in pipeline/canopy_pipeline.py (nearest real band centre). */
export const INDICES: { name: string; family: Family; reliability: Reliability; fn: Fn }[] = [
  { name: "CIre", family: "chlorophyll", reliability: "trusted", fn: (R) => R(755) / R(717) - 1 },
  { name: "MTCI", family: "chlorophyll", reliability: "unreliable", fn: (R) => (R(755) - R(704)) / (R(704) - R(678)) },
  { name: "NDRE", family: "chlorophyll", reliability: "trusted", fn: (R) => nd(R(794), R(717)) },
  { name: "IRECI", family: "chlorophyll", reliability: "unreliable", fn: (R) => (R(781) - R(665)) / (R(704) / R(742)) },
  { name: "S2REP", family: "chlorophyll", reliability: "unreliable", fn: (R) => 704 + 35 * (((R(781) + R(665)) / 2) - R(704)) / (R(742) - R(704)) },
  { name: "REP_LE", family: "chlorophyll", reliability: "unreliable", fn: (R) => 704 + 40 * (((R(665) + R(781)) / 2) - R(704)) / (R(742) - R(704)) },
  { name: "REP_extrap", family: "chlorophyll", reliability: "unreliable", fn: (_R, b) => {
    const [l1, l2, l3, l4] = [678, 704, 730, 755].map((x) => WL[near(x)]);
    const m1 = (deriv(b, 704) - deriv(b, 678)) / (l2 - l1), m2 = (deriv(b, 755) - deriv(b, 730)) / (l4 - l3);
    return ((deriv(b, 730) - m2 * l3) - (deriv(b, 678) - m1 * l1)) / (m1 - m2);
  } },
  { name: "Maccioni", family: "chlorophyll", reliability: "unreliable", fn: (R) => (R(781) - R(704)) / (R(781) - R(678)) },
  { name: "SR705", family: "chlorophyll", reliability: "use with care", fn: (R) => R(755) / R(717) },
  { name: "ND705", family: "chlorophyll", reliability: "trusted", fn: (R) => nd(R(755), R(717)) },
  { name: "VOG1", family: "chlorophyll", reliability: "trusted", fn: (R) => R(742) / R(717) },
  { name: "VOG2", family: "chlorophyll", reliability: "use with care", fn: (R) => (R(730) - R(742)) / (R(717) + R(730)) },
  { name: "NDI_704_665", family: "chlorophyll", reliability: "use with care", fn: (R) => nd(R(704), R(665)) },
  { name: "REAI", family: "chlorophyll", reliability: "use with care", fn: (_R, b) => reai(b) },
  { name: "Rededge_dr", family: "chlorophyll", reliability: "use with care", fn: (_R, b) => reai(b) },
  { name: "NDVI", family: "structure", reliability: "trusted", fn: (R) => nd(R(794), R(665)) },
  { name: "NIRv", family: "photosynthesis", reliability: "trusted", fn: (R) => nd(R(794), R(665)) * R(794) },
  { name: "kNDVI", family: "photosynthesis", reliability: "trusted", fn: (R) => Math.tanh(nd(R(794), R(665)) ** 2) },
  { name: "EVI2", family: "photosynthesis", reliability: "trusted", fn: (R) => 2.5 * (R(794) - R(665)) / (R(794) + 2.4 * R(665) + 1) },
  { name: "FCVI", family: "photosynthesis", reliability: "use with care", fn: (R) => R(794) - (R(665) + R(794)) / 2 },
  { name: "SCCCI", family: "photosynthesis", reliability: "use with care", fn: (R) => nd(R(794), R(717)) / nd(R(794), R(665)) },
  { name: "R755", family: "photosynthesis", reliability: "use with care", fn: (R) => R(755) },
  { name: "R936", family: "photosynthesis", reliability: "use with care", fn: (R) => R(936) },
  { name: "RVI_SR", family: "photosynthesis", reliability: "trusted", fn: (R) => R(794) / R(665) },
  { name: "RDVI", family: "photosynthesis", reliability: "trusted", fn: (R) => (R(794) - R(665)) / Math.sqrt(R(794) + R(665)) },
  { name: "TTVI", family: "structure", reliability: "unreliable", fn: (R) => 0.5 * Math.abs(43 * (R(859) - R(742)) - 125 * (R(781) - R(742))) },
  { name: "NAOC", family: "structure", reliability: "use with care", fn: (_R, b) => {
    let s = 0, m = -Infinity; const i0 = near(665), i1 = near(781);
    for (let i = i0; i <= i1; i++) { s += b[i]; m = Math.max(m, b[i]); }
    return 1 - s / (i1 - i0 + 1) / m;
  } },
  { name: "ISI", family: "structure", reliability: "use with care", fn: (R) => R(975) - R(755) },
  { name: "RVSI", family: "stress", reliability: "use with care", fn: (R) => (R(717) + R(755)) / 2 - R(742) },
  { name: "REDSI", family: "stress", reliability: "unreliable", fn: (R) => (40 * (R(781) - R(665)) - 118 * (R(704) - R(665))) / (2 * R(665)) },
  { name: "MRESRI", family: "stress", reliability: "unreliable", fn: (R) => (R(755) - R(730)) / (R(755) + R(730) - 2 * R(717)) },
  { name: "WI_WBI", family: "water", reliability: "trusted", fn: (R) => R(897) / R(962) },
  { name: "Ctr2", family: "stress", reliability: "trusted", fn: (R) => R(691) / R(755) },
  { name: "Ctr4", family: "stress", reliability: "trusted", fn: (R) => R(704) / R(755) },
  { name: "Ctr5", family: "stress", reliability: "trusted", fn: (R) => R(691) / R(665) },
  { name: "NDI45", family: "stress", reliability: "use with care", fn: (R) => nd(R(755), R(717)) },
];
export const INDEX_BY_NAME = new Map(INDICES.map((d) => [d.name, d]));
export const TRUSTED_INDICES = INDICES.filter((d) => d.reliability === "trusted").map((d) => d.name);

export function indexPalette(name: string, override?: string): (t: number) => string {
  if (override && override !== "auto" && PALETTES[override]) return PALETTES[override].fn;
  const d = INDEX_BY_NAME.get(name);
  return PALETTES[d ? FAMILY_PALETTE[d.family] : "viridis"].fn;
}

export function indexOptionsGrouped() {
  return INDICES.map((d) => ({ value: d.name, label: d.reliability === "trusted" ? d.name : `${d.name} (${d.reliability})`, group: FAMILY_LABEL[d.family] }));
}

/** A frame as stored in public/sample: uint16, band-major (25 x height x width). */
export interface Cube { data: Uint16Array; width: number; height: number; bands: number; camera: string; max: number }

/** Pixels where any band is saturated or the scene is almost black. Shown in grey in index images. */
export function badMask(c: Cube): Uint8Array {
  const n = c.width * c.height, m = new Uint8Array(n), sat = Math.min(1020, c.max);
  for (let p = 0; p < n; p++) {
    let mx = 0, s = 0;
    for (let b = 0; b < c.bands; b++) { const v = c.data[b * n + p]; s += v; if (v > mx) mx = v; }
    if (mx >= sat || s / c.bands < 12) m[p] = 1;
  }
  return m;
}

/** Index value per pixel. Counts are divided by the camera's reference counts and multiplied by the flat reference
 *  reflectance, exactly as the index stage does, so the values are on the same scale as the tile tables. */
export function computeIndex(c: Cube, name: string, refCounts: number[], refRefl = 0.3): Float32Array {
  const def = INDEX_BY_NAME.get(name);
  const n = c.width * c.height, out = new Float32Array(n);
  if (!def) return out.fill(NaN);
  const b = new Float64Array(c.bands);
  const idx = new Map<number, number>();
  const R = (nm: number) => { let k = idx.get(nm); if (k == null) { k = near(nm); idx.set(nm, k); } return b[k]; };
  for (let p = 0; p < n; p++) {
    for (let k = 0; k < c.bands; k++) b[k] = (refRefl * c.data[k * n + p]) / (refCounts[k] || 1);
    const v = def.fn(R, b);
    out[p] = Number.isFinite(v) ? v : NaN;
  }
  return out;
}

export function quantileRange(v: Float32Array, mask?: Uint8Array, lo = 0.02, hi = 0.98): [number, number] {
  const a: number[] = [];
  for (let i = 0; i < v.length; i++) if (!(mask && mask[i]) && Number.isFinite(v[i])) a.push(v[i]);
  if (!a.length) return [0, 1];
  a.sort((x, y) => x - y);
  const q = (t: number) => a[Math.min(a.length - 1, Math.max(0, Math.floor(t * (a.length - 1))))];
  const r: [number, number] = [q(lo), q(hi)];
  if (r[0] === r[1]) r[1] = r[0] + 1e-6;
  return r;
}

/** Paint index values into RGBA pixels with a palette; masked or missing pixels are grey. */
export function paintIndex(img: ImageData, v: Float32Array, domain: [number, number], palette: (t: number) => string, mask?: Uint8Array) {
  const lut: [number, number, number][] = d3.range(256).map((i) => { const c = d3.rgb(palette(0.04 + (0.96 * i) / 255)); return [c.r, c.g, c.b]; });
  const [lo, hi] = domain, span = hi - lo || 1;
  for (let p = 0; p < v.length; p++) {
    const o = p * 4;
    if ((mask && mask[p]) || !Number.isFinite(v[p])) { img.data[o] = 128; img.data[o + 1] = 128; img.data[o + 2] = 128; img.data[o + 3] = 255; continue; }
    const t = Math.max(0, Math.min(255, Math.round(((v[p] - lo) / span) * 255)));
    const c = lut[t];
    img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
  }
}

/** Colour composites: three bands shown as red, green and blue. */
export const COMPOSITES = [
  { id: "cir", label: "Colour infrared", bands: [794, 717, 665], note: "Red = 794 nm (near-infrared), green = 717 nm (red edge), blue = 665 nm (red). Leaves show red; brighter red means more leaf." },
  { id: "rededge", label: "Red edge", bands: [742, 704, 665], note: "Red = 742 nm, green = 704 nm, blue = 665 nm. Spreads the red edge, where chlorophyll changes show first." },
  { id: "nir", label: "Near-infrared structure", bands: [859, 794, 717], note: "Red = 859 nm, green = 794 nm, blue = 717 nm. Shows canopy structure and shading." },
  { id: "water", label: "Water bands", bands: [897, 936, 962], note: "Red = 897 nm, green = 936 nm, blue = 962 nm. The 962 nm band dips where leaves hold more water." },
];
export const nearestBand = near;
