#!/usr/bin/env python3
"""
canopy_pipeline.py - preprocessing pipeline for BIFoR FACE 5x5 mosaic (25-band) images.

Handles ALL naming conventions in the 2026 data ("<camera#>-image_<YYYYMMDD>_<HHMMSS><suffix>.<ext>"):
    .png            (Jan 1-12)          -> catalogued; spectral only if its content is a 25-band image
    .tiff           (Jan 12 - Feb, no suffix)
    _raw.tiff       (Mar - Jun)
    _cube.tiff      (Mar 10 - Jun)
The file NAME is never trusted for processing. Every image is READ and CLASSIFIED by content:
    mosaic  : 2-D uint16 image (the raw 5x5 snapshot mosaic, expected 1088x2048)
    mosaic8 : 2-D uint8 image of exactly 1088x2048 = the same mosaic stored in 8 bits (Jan 1 - Mar 10).
              Confirmed by the 25-position pattern test (corr 0.989, spread 0.167). Converted to
              10-bit-equivalent DN by x4. A per-frame check (pattern_spread) flags any 8-bit frame
              that does NOT have the mosaic pattern, so ordinary pictures are never used as spectra.
    cube    : 25 bands (25,H,W) or (H,W,25), expected 25x217x409
    rgb     : 3/4 channel image (not spectral)
    gray    : 2-D non-uint16 image, e.g. 8-bit (not spectral)
    unknown : anything else
Mosaic and cube are converted to the same representation (25,H,W, unshifted DN) before any analysis.
When a frame exists in several forms (same camera + timestamp), ONE is used ("primary"):
    mosaic (10-bit) > cube > mosaic8 (8-bit); a frame that exists only as a cube / mosaic8 is still used.

Project folder on this PC: D:\\# Mohid-FYP\\canopy     Data: D:\\# Mohid-FYP\\Dataset\\Dataset 245 / Dataset 246  (see PROJECT_DIR / DATA_DIR below)
Subcommands
-----------
  inventory      Scan folders, classify + QC every image -> inventory.csv (+ *_unmatched.csv)
  verify-cubes   Check on a random sample that cube == rearranged raw (safe-to-delete test)
  check-8bit     Auto-pick midday frames from the inventory and test whether the 8-bit 'gray' images
                 are really 8-bit raw mosaics
  daily-summary  Per camera/day summary + analysis_frames.csv (usable frames inside a midday window)
  tile-qc        Drop bad (sky/clipped) tiles; build compact daily per-tile spectra table
  phenology      Shared camera curve vs tile-specific rise (change point, slope, z) + maps
  deep           Dense frame-level stage: sun-angle correction + dynamic-factor model (needs intraday_ts.py, advanced_ts.py)
  lstm-all       LSTM for every index, merged into lstm_all_results.csv (needs ts_models.py)
  dashboard      Rebuild canopy_dashboard.html (needs build_dashboard.py)
  rebase-paths   Re-point stored file paths after moving to another PC/folder
  merge-csv      Concatenate CSV files matching a pattern (combine monthly spectra)
  track-shift    Daily camera-movement measurement (so ROI masks can follow the camera)
  auto-rois      Fully automatic ROIs: tile grid over canopy, towers/poles/shadow excluded (no clicking)
  draw-rois      Interactive polygon drawing on a midday frame -> labels_<camera>.npy
  overlay-rois   Check ROI outlines on one frame per month (optionally shift-corrected)
  quicklook      Auto-pick midday frames per month, write PNGs with a pixel grid, test camera stability
  make-band-map  Write a template band_map.json (cube band index -> wavelength nm)
  cube           any spectral image -> unshifted, optionally band-registered cube (.npy)
  roi-spectra    Per-ROI median/IQR spectra per frame from a label mask -> spectra.csv
  indices        Vegetation indices per ROI/frame from spectra.csv -> indices.csv
  compare        Array-level treatment-vs-control summary from indices.csv

Verified on the sample frames: raw = 10-bit data left-shifted by 6 bits; cube band b = raw[r::5, s::5]
with (r, s) = divmod(b, 5); cube band order is MOSAIC order (not wavelength order) so you MUST supply
band_map.json; bands are mis-registered by up to ~0.8 cube pixels.

Dependencies: numpy, pandas, opencv-python, tifffile, scipy (compare only).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

# ---- this PC's layout (edit here if the folders move again) ----------------------------------------
PROJECT_DIR = r"D:\# Mohid-FYP\canopy"                  # outputs, CSVs, labels, logs
DATA_DIR = r"D:\# Mohid-FYP\Dataset"                    # contains "Dataset 245" and "Dataset 246"
DEFAULT_ROOTS = [DATA_DIR + r"\Dataset 245\2026", DATA_DIR + r"\Dataset 246\2026"]
# -----------------------------------------------------------------------------------------------------
PATTERN = 5  # 5x5 mosaic -> 25 bands
N_BANDS = PATTERN ** 2
EXPECTED_MOSAIC = (1088, 2048)
EXPECTED_CUBE = (N_BANDS, 217, 409)
SPECTRAL_TYPES = ("mosaic", "mosaic8", "cube")
MOSAIC_TYPES = ("mosaic", "mosaic8")
SCALE_8BIT = 4  # 8-bit -> 10-bit-equivalent DN (night level 2 x 4 = 8 matches the 10-bit night level)
MIN_PATTERN_SPREAD = 0.05  # real mosaics ~0.18, ordinary pictures ~0.004
IMG_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}

# "<cam>-image_<date>_<time>[_raw|_cube].<ext>"  - suffix optional, extension any common image type
NAME_RE = re.compile(
    r"^(?P<cam>\d+)-image_(?P<date>\d{8})_(?P<time>\d{6})(?:_(?P<suffix>raw|cube))?"
    r"\.(?P<ext>tiff?|png|jpe?g|bmp)$", re.I)
SERIAL_RE = re.compile(r"^\d{12}$")                       # e.g. 057400066245
DATASET_RE = re.compile(r"^Dataset[ _-]*(\d+)$", re.I)    # e.g. "Dataset 245"


class NotSpectral(Exception):
    pass


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #

def camera_from_path(p: Path) -> str | None:
    for part in p.parts:
        if SERIAL_RE.match(part):
            return part
        m = DATASET_RE.match(part)
        if m:
            return m.group(1)
    return None


def parse_name(path: str | Path) -> dict | None:
    """Camera = serial folder or 'Dataset NNN' folder (fallback: filename prefix)."""
    p = Path(path)
    m = NAME_RE.match(p.name)
    if not m:
        return None
    ts = pd.to_datetime(m["date"] + m["time"], format="%Y%m%d%H%M%S")
    return {"camera": camera_from_path(p) or m["cam"], "prefix": m["cam"], "timestamp": ts,
            "suffix": (m["suffix"] or "none").lower(), "ext": "." + m["ext"].lower()}


# --------------------------------------------------------------------------- #
# Reading + classification (content based, name independent)
# --------------------------------------------------------------------------- #

def read_image(path: str | Path) -> np.ndarray:
    """Read any image unchanged. TIFF: tifffile first (multi-page cubes), OpenCV as fallback
    (decodes LZW/predictor without imagecodecs). PNG/JPG: OpenCV."""
    p = str(path)
    if Path(p).suffix.lower() in (".tif", ".tiff"):
        try:
            import tifffile
            return tifffile.imread(p)
        except Exception:
            pass
        ok, pages = cv2.imreadmulti(p, flags=cv2.IMREAD_UNCHANGED)
        if ok and pages:
            return pages[0] if len(pages) == 1 else np.stack(pages)
        raise ValueError("unreadable TIFF")
    img = cv2.imread(p, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("unreadable image")
    return img


def classify(arr: np.ndarray) -> tuple[str, np.ndarray]:
    """Decide what an image is from its content. Cubes are returned as (25, H, W)."""
    if arr.ndim == 2:
        if arr.dtype == np.uint16:
            return "mosaic", arr
        if arr.dtype == np.uint8 and arr.shape == EXPECTED_MOSAIC:
            return "mosaic8", arr
        return "gray", arr
    if arr.ndim == 3:
        if arr.shape[0] == N_BANDS:
            return "cube", arr
        if arr.shape[-1] == N_BANDS:
            return "cube", np.moveaxis(arr, -1, 0)
        if arr.shape[-1] in (3, 4):
            return "rgb", arr
        if arr.shape[0] in (3, 4):
            return "rgb", np.moveaxis(arr, 0, -1)
    return "unknown", arr


def detect_shift(arr: np.ndarray) -> int:
    """Number of always-zero low bits (6 for 10-bit data stored in 16 bits)."""
    acc = int(np.bitwise_or.reduce(arr.ravel()))
    return (acc & -acc).bit_length() - 1 if acc else 0


def bit_info(arr: np.ndarray) -> tuple[int, int]:
    """(shift, full_scale) - (6, 1023) for 10-bit stored in 16 bits (<<6), (0, 255) for 8-bit.
    Some frames (first ones after the 10 Mar software change) hold UNSHIFTED 10-bit values: shift 0
    but max <= 1023 -> full scale 1023, not 65535."""
    if arr.dtype == np.uint8:
        return 0, 255
    shift = detect_shift(arr.astype(np.uint16))
    if shift == 0:
        mx = int(arr.max())
        return 0, 1023 if mx <= 1023 else 4095 if mx <= 4095 else 65535
    return shift, (1 << (16 - shift)) - 1


def unshift(arr: np.ndarray, shift: int | None = None) -> tuple[np.ndarray, int]:
    shift = detect_shift(arr) if shift is None else shift
    return (arr >> shift).astype(np.uint16), shift


def mosaic_to_cube(mosaic: np.ndarray, n: int = PATTERN) -> np.ndarray:
    """(H, W) mosaic -> (n*n, H//n, W//n). Band b = mosaic[r::n, s::n], (r, s)=divmod(b, n)."""
    h, w = (mosaic.shape[0] // n) * n, (mosaic.shape[1] // n) * n
    m = mosaic[:h, :w]
    cube = np.empty((n * n, h // n, w // n), dtype=mosaic.dtype)
    for b in range(n * n):
        r, s = divmod(b, n)
        cube[b] = m[r::n, s::n]
    return cube


def load_spectral(path: str | Path) -> tuple[np.ndarray, dict]:
    """ANY spectral image (raw mosaic or cube, any suffix/extension) -> (25,H,W) unshifted uint16."""
    arr = read_image(path)
    kind, arr = classify(arr)
    if kind not in SPECTRAL_TYPES:
        raise NotSpectral(f"{Path(path).name}: detected '{kind}' image, shape {arr.shape}, "
                          f"dtype {arr.dtype} - not a 25-band spectral image")
    if kind == "mosaic8":  # 8-bit mosaic -> 10-bit-equivalent counts
        dn, shift = arr.astype(np.uint16) * SCALE_8BIT, 0
        return mosaic_to_cube(dn), {"image_type": kind, "bit_shift": shift}
    dn, shift = unshift(arr)
    cube = mosaic_to_cube(dn) if kind == "mosaic" else dn
    return cube, {"image_type": kind, "bit_shift": shift}


# --------------------------------------------------------------------------- #
# Band registration / calibration
# --------------------------------------------------------------------------- #

def estimate_band_shifts(cube: np.ndarray, ref_band: int = 12) -> np.ndarray:
    """Sub-pixel (dx, dy) of each band vs a reference band via phase correlation (an estimate -
    spectral content differs between bands, so sanity-check against the sensor geometry)."""
    f = cube.astype(np.float32)
    win = cv2.createHanningWindow(f.shape[2:0:-1], cv2.CV_32F)
    ref = f[ref_band]
    out = np.zeros((cube.shape[0], 2), np.float32)
    for b in range(cube.shape[0]):
        (dx, dy), _ = cv2.phaseCorrelate(ref, f[b], win)
        out[b] = (dx, dy)
    return out


def register_bands(cube: np.ndarray, shifts: np.ndarray) -> np.ndarray:
    out = np.empty(cube.shape, np.float32)
    h, w = cube.shape[1:]
    for b in range(cube.shape[0]):
        dx, dy = shifts[b]
        M = np.float32([[1, 0, -dx], [0, 1, -dy]])
        out[b] = cv2.warpAffine(cube[b].astype(np.float32), M, (w, h),
                                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def calibrate(cube_dn: np.ndarray, dark: np.ndarray | None = None,
              white: np.ndarray | None = None, white_reflectance: float = 0.99,
              exposure: float | None = None, white_exposure: float | None = None) -> np.ndarray:
    """Counts -> reflectance (flat-field with a white reference). Without `white`: dark-subtracted
    counts only (relative, NOT reflectance)."""
    x = cube_dn.astype(np.float32)
    if dark is not None:
        x = x - dark.astype(np.float32)
    if white is None:
        return x
    w = white.astype(np.float32) - (dark.astype(np.float32) if dark is not None else 0)
    if exposure and white_exposure:
        w = w * (exposure / white_exposure)
    w = np.where(w <= 0, np.nan, w)
    if w.ndim == 1:
        w = w[:, None, None]
    return np.clip(x / w * white_reflectance, 0, 1.5)


# --------------------------------------------------------------------------- #
# inventory / QC
# --------------------------------------------------------------------------- #

def qc_one(path: str) -> dict:
    info = parse_name(path) or {"camera": None, "prefix": None, "timestamp": pd.NaT,
                                "suffix": None, "ext": Path(path).suffix.lower()}
    row = {"file": path, **info, "ok": False, "error": "", "image_type": None,
           "spectral": False, "shape_ok": False}
    try:
        arr = read_image(path)
        kind, arr = classify(arr)
        shift, full = bit_info(arr)
        dn = (arr >> shift) if shift else arr
        p1, p50, p99 = np.percentile(dn, [1, 50, 99])
        shape_ok = ((arr.shape == EXPECTED_MOSAIC) if kind in MOSAIC_TYPES
                    else (arr.shape == EXPECTED_CUBE) if kind == "cube" else False)
        row.update(
            ok=True, image_type=kind, spectral=kind in SPECTRAL_TYPES, shape_ok=bool(shape_ok),
            shape="x".join(map(str, arr.shape)), dtype=str(arr.dtype), bit_shift=shift,
            full_scale=full, dn_min=int(dn.min()), dn_max=int(dn.max()), dn_mean=float(dn.mean()),
            dn_p1=float(p1), dn_median=float(p50), dn_p99=float(p99),
            frac_saturated=float((dn >= 0.98 * full).mean()),
            frac_dark=float((dn < 0.05 * full).mean()),
            headroom=float(dn.max() / full),
        )
        if kind in MOSAIC_TYPES:  # 25-position pattern: ~0.18 for a real mosaic, ~0 for an ordinary picture
            row["pattern_spread"] = float(mosaic_pattern(dn).std())
    except Exception as e:  # corrupted / unreadable frame
        row["error"] = repr(e)
    return row


def add_flags(df: pd.DataFrame, dark_frac: float = 0.5, sat_frac: float = 0.10,
              min_median: float = 150, min_spread: float = MIN_PATTERN_SPREAD) -> pd.DataFrame:
    """gap/duplicate/primary/dark/saturation flags.
    primary : one spectral image per (camera, timestamp) - mosaic preferred over cube.
    dark    : median < min_median DN (of 1023, scaled for other bit depths) OR >50% of pixels under
              5% of full scale OR much darker than the camera median.
    gap_min : minutes since the previous distinct timestamp of the same camera (all image types)."""
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.drop(columns=[c for c in ("gap_min", "primary", "_rank") if c in df.columns])
    for c in ("ok", "spectral", "shape_ok"):
        df[c] = df[c].fillna(False).astype(bool)

    ts = df[["camera", "timestamp"]].drop_duplicates().sort_values(["camera", "timestamp"])
    ts["gap_min"] = ts.groupby("camera")["timestamp"].diff().dt.total_seconds() / 60
    df = df.merge(ts, on=["camera", "timestamp"], how="left")

    df["duplicate_ts"] = df.duplicated(["camera", "timestamp", "image_type"], keep=False)

    spec = df["ok"] & df["spectral"] & df["shape_ok"]
    df["_rank"] = df["image_type"].map({"mosaic": 0, "cube": 1, "mosaic8": 2}).where(spec)
    first = (df[spec].sort_values(["camera", "timestamp", "_rank"])
             .drop_duplicates(["camera", "timestamp"]).index)
    df["primary"] = df.index.isin(first)
    df = df.drop(columns="_rank")

    bright = df["dn_median"] / df["full_scale"]
    cam_med = bright.groupby(df["camera"]).transform("median")
    df["flag_dark"] = ((bright < min_median / 1023) | (df["frac_dark"] > 0.5)
                       | (bright < dark_frac * cam_med))
    df["flag_saturation"] = df["frac_saturated"] > sat_frac
    if "pattern_spread" not in df.columns:
        df["pattern_spread"] = np.nan
    # an 8-bit frame that is bright enough but has no mosaic pattern is NOT a spectral frame
    df["flag_not_mosaic"] = ((df["image_type"] == "mosaic8") & ~df["flag_dark"]
                             & (df["pattern_spread"].fillna(0) < min_spread))
    df["flag_ok_for_analysis"] = (df["ok"] & df["primary"] & ~df["flag_dark"] & ~df["flag_saturation"]
                                  & ~df["flag_not_mosaic"] & ~df["duplicate_ts"])
    return df


def discover(roots: list[str], include_all: bool):
    """Walk the roots; return (files_to_process, unmatched_images, summary_table, n_redundant_cubes)."""
    cands, unmatched = [], []
    for root in roots:
        for p in Path(root).rglob("*"):
            if not p.is_file():
                continue
            m = NAME_RE.match(p.name)
            if m:
                cands.append((p, m))
            elif p.suffix.lower() in IMG_EXT:
                unmatched.append({"folder": str(p.parent), "file": p.name, "ext": p.suffix.lower()})
    key = lambda p, m: (str(p.parent), m["cam"], m["date"], m["time"])
    raw_keys = {key(p, m) for p, m in cands if (m["suffix"] or "").lower() == "raw"}
    files, redundant = [], 0
    for p, m in cands:
        if (m["suffix"] or "").lower() == "cube" and key(p, m) in raw_keys and not include_all:
            redundant += 1  # same frame already covered by its raw file
            continue
        files.append(str(p))
    summ = pd.DataFrame([{"folder": str(p.parent), "suffix": (m["suffix"] or "none").lower(),
                          "ext": m["ext"].lower()} for p, m in cands])
    return sorted(set(files)), unmatched, summ, redundant


def cmd_inventory(a):
    """Several root folders allowed. --resume skips files already in the output CSV and checkpoints
    after every chunk, so an interrupted run loses at most one chunk."""
    files, unmatched, summ, redundant = discover(a.roots, a.all_files)
    if len(summ):
        print("\nFiles found, by folder / suffix / extension:", file=sys.stderr)
        print(summ.groupby(["folder", "suffix", "ext"]).size().rename("n").to_string(), file=sys.stderr)
    print(f"\n{len(files)} files to QC; {redundant} cube files skipped (their raw file of the same "
          f"frame is already covered; use --all-files to QC them too)", file=sys.stderr)
    if unmatched:
        um = pd.DataFrame(unmatched)
        um_path = str(Path(a.out).with_name(Path(a.out).stem + "_unmatched.csv"))
        um.to_csv(um_path, index=False)
        print(f"WARNING: {len(um)} image files do NOT match '<cam>-image_<date>_<time>[_raw|_cube].<ext>' "
              f"and were NOT processed. Listed in {um_path}", file=sys.stderr)
        for (folder, ext), g in um.groupby(["folder", "ext"]):
            print(f"  {folder} [{ext}] {len(g)} files, e.g. {g.file.iloc[0]}", file=sys.stderr)

    done = pd.DataFrame()
    if a.resume and Path(a.out).exists():
        done = pd.read_csv(a.out, parse_dates=["timestamp"], dtype={"camera": str, "prefix": str}, low_memory=False)
        if "image_type" not in done.columns:
            print("existing CSV is from an older script version (no image_type column) - "
                  "ignoring it and re-reading all files", file=sys.stderr)
            done = pd.DataFrame()
        else:
            # rows produced by an older script version that must be re-read:
            #  - 8-bit 1088x2048 images then labelled 'gray' (now recognised as 'mosaic8')
            #  - 10-bit frames stored UNshifted (bit_shift 0): their full scale was wrong
            stale = (((done["image_type"] == "gray") & (done["shape"] == "x".join(map(str, EXPECTED_MOSAIC)))
                      & (done["dtype"] == "uint8"))
                     | ((done["image_type"] == "mosaic") & (done["bit_shift"] == 0)))
            if stale.any():
                print(f"re-reading {int(stale.sum())} rows labelled by an older script version "
                      f"(8-bit images / unshifted 10-bit frames)", file=sys.stderr)
                done = done[~stale]
            files = [f for f in files if f not in set(done["file"])]
            print(f"resuming: {len(done)} already done, {len(files)} to go", file=sys.stderr)
    rows = done.to_dict("records")
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i in range(0, len(files), a.chunk):
            rows += list(ex.map(qc_one, files[i:i + a.chunk], chunksize=8))
            pd.DataFrame(rows).to_csv(a.out, index=False)  # checkpoint
            print(f"  {min(i + a.chunk, len(files))}/{len(files)}", file=sys.stderr, flush=True)
    df = add_flags(pd.DataFrame(rows), a.dark_frac, a.sat_frac, a.min_median, a.min_spread)
    df = df.sort_values(["camera", "timestamp", "image_type"]).reset_index(drop=True)
    df.to_csv(a.out, index=False)
    print("\nImages by camera / detected type:")
    print(df.groupby(["camera", "image_type"], dropna=False).size().rename("n").to_string())
    print("\nPer camera:")
    print(df.groupby("camera")[["ok", "primary", "flag_dark", "flag_saturation", "flag_not_mosaic",
                                "duplicate_ts", "flag_ok_for_analysis"]].sum().to_string())
    print("\nUsable frames per camera / month / source:")
    ok = df[df["flag_ok_for_analysis"]]
    print(ok.groupby(["camera", ok["timestamp"].dt.to_period("M"), "image_type"]).size()
          .rename("usable").to_string())
    print(f"\nwrote {a.out}")


# --------------------------------------------------------------------------- #
# verify that cube files really equal the rearranged raw files
# --------------------------------------------------------------------------- #

def cmd_verify_cubes(a):
    pairs = []
    for root in a.roots:
        for p in Path(root).rglob("*_raw.tif*"):
            c = p.with_name(re.sub(r"_raw(?=\.tif)", "_cube", p.name, flags=re.I))
            if c.exists():
                pairs.append((p, c))
    print(f"{len(pairs)} raw/cube pairs found", file=sys.stderr)
    rng = np.random.default_rng(a.seed)
    idx = rng.choice(len(pairs), size=min(a.n, len(pairs)), replace=False) if pairs else []
    rows = []
    for i in idx:
        r, c = pairs[i]
        try:
            cr, _ = load_spectral(r)
            cc, _ = load_spectral(c)
            same = cr.shape == cc.shape and bool(np.array_equal(cr, cc))
            frac = float((cr != cc).mean()) if cr.shape == cc.shape else np.nan
            rows.append({"raw": str(r), "cube": str(c), "identical": same, "frac_values_differ": frac,
                         "raw_shape": cr.shape, "cube_shape": cc.shape, "error": ""})
        except Exception as e:
            rows.append({"raw": str(r), "cube": str(c), "identical": False, "error": repr(e)})
    df = pd.DataFrame(rows)
    df.to_csv(a.out, index=False)
    if len(df):
        print(f"{int(df.identical.sum())}/{len(df)} sampled pairs are identical -> {a.out}")
        bad = df[~df.identical]
        if len(bad):
            print("MISMATCHES (do not delete those cubes):")
            print(bad[["raw", "frac_values_differ", "error"]].to_string(index=False))
        else:
            print("All sampled cubes equal the rearranged raw data.")


# --------------------------------------------------------------------------- #
# are the 8-bit "gray" images really mosaics?  (fully automatic)
# --------------------------------------------------------------------------- #

def mosaic_pattern(img: np.ndarray) -> np.ndarray:
    """Mean of each of the 25 mosaic positions, divided by their average. A real 5x5 mosaic has a
    strongly non-flat pattern (each filter has a different sensitivity); an ordinary picture is flat."""
    h, w = (img.shape[0] // PATTERN) * PATTERN, (img.shape[1] // PATTERN) * PATTERN
    p = np.array([img[r:h:PATTERN, s:w:PATTERN].mean() for r in range(PATTERN) for s in range(PATTERN)], float)
    return p / p.mean()


def _midday_pick(df: pd.DataFrame, n: int = 1) -> pd.DataFrame:
    """Frames closest to 12:00 (UTC) from distinct days."""
    df = df.sort_values("hrdiff")
    df = df.drop_duplicates("day")
    return df.head(n)


def cmd_check_8bit(a):
    """Reads the inventory, picks suitable frames itself, and compares each gray image's 25-position
    pattern with a real mosaic of the SAME camera (reference = midday frames from --ref-month)."""
    inv = pd.read_csv(a.inventory, dtype={"camera": str}, parse_dates=["timestamp"], low_memory=False)
    inv = inv[inv["ok"] == True].copy()
    inv["bright"] = inv["dn_median"] / inv["full_scale"]
    inv["hrdiff"] = (inv["timestamp"].dt.hour + inv["timestamp"].dt.minute / 60 - 12).abs()
    inv["day"] = inv["timestamp"].dt.date
    inv["month"] = inv["timestamp"].dt.to_period("M").astype(str)
    good = inv["bright"].between(0.3, 0.7) & (inv["frac_saturated"] < 0.1) & (inv["hrdiff"] <= a.max_hours)
    rows = []
    for cam, c in inv.groupby("camera"):
        gc = good.loc[c.index]
        refs = _midday_pick(c[gc & (c.image_type == "mosaic") & (c.timestamp.dt.month == a.ref_month)], 2)
        if len(refs) < 2:
            print(f"camera {cam}: not enough midday mosaic frames in month {a.ref_month} for a reference "
                  f"(try --ref-month or --max-hours)", file=sys.stderr)
            continue
        ref_pats = [mosaic_pattern(unshift(read_image(f))[0]) for f in refs["file"]]
        ref = ref_pats[0]
        sanity = float(np.corrcoef(ref_pats[0], ref_pats[1])[0, 1])
        print(f"\ncamera {cam}: reference = {refs.file.iloc[0]}\n   sanity (two real mosaics from different "
              f"days): correlation {sanity:.4f}, spread {ref.std():.3f}")
        gray = c[gc & c.image_type.isin(["gray", "mosaic8"])]
        for (ext, month), g in gray.groupby(["ext", "month"]):
            for _, r in _midday_pick(g, a.per_group).iterrows():
                try:
                    t = mosaic_pattern(read_image(r["file"]))
                except Exception as e:
                    print(f"   cannot read {r['file']}: {e!r}")
                    continue
                corr, spread = float(np.corrcoef(ref, t)[0, 1]), float(t.std())
                # spread (strength of the 25-position pattern) is the decisive number: ~0.17 mosaic vs ~0.004
                # ordinary picture. Correlation only says how similar the LIGHT SPECTRUM is to the reference
                # (overcast/low-sun days correlate less), so it must not veto a high-spread frame.
                if corr > 0.90 and spread > 0.10:
                    verdict = "8-bit MOSAIC"
                elif spread < 0.02:
                    verdict = "ordinary picture (no mosaic pattern)"
                else:
                    verdict = "inconclusive"
                rows.append({"camera": cam, "ext": ext, "month": month, "file": r["file"],
                             "timestamp": r["timestamp"], "correlation": round(corr, 4),
                             "spread": round(spread, 4), "verdict": verdict})
    if not rows:
        print("No gray frames matched the midday/brightness criteria (try --max-hours 3).")
        return
    res = pd.DataFrame(rows)
    res.to_csv(a.out, index=False)
    print("\n" + res[["camera", "ext", "month", "timestamp", "correlation", "spread", "verdict"]].to_string(index=False))
    print("\nOverall per camera:")
    print(res.groupby(["camera", "verdict"]).size().rename("n_tests").to_string())
    allm = (res.verdict == "8-bit MOSAIC").all()
    print("\n=> " + ("All tested 8-bit images have the mosaic pattern. They are read as 'mosaic8' "
                       "(x4 scaling to 10-bit equivalent) by this script." if allm else
                       "Some tested frames are not clear mosaics - see the table. 'inconclusive' with spread > 0.10 still "
                       "has a mosaic pattern (different light spectrum); a spread near 0 means an ordinary picture."))
    print(f"wrote {a.out}")


# --------------------------------------------------------------------------- #
# daily summary + analysis-frame selection
# --------------------------------------------------------------------------- #

def cmd_daily_summary(a):
    """One row per camera and day, plus analysis_frames.csv = usable frames inside a midday window
    (default 10:00-14:00 UTC, which limits sun-angle effects and cuts the processing load).
    analysis_frames.csv can be given straight to roi-spectra in place of the full inventory."""
    inv = pd.read_csv(a.inventory, dtype={"camera": str}, parse_dates=["timestamp"], low_memory=False)
    inv = inv[inv["ok"] == True].copy()
    inv["day"] = inv["timestamp"].dt.normalize()
    inv["hour"] = inv["timestamp"].dt.hour + inv["timestamp"].dt.minute / 60
    inv["bright"] = inv["dn_median"] / inv["full_scale"]
    inv["contrast"] = inv["dn_p99"] / inv["dn_median"].replace(0, np.nan)  # untested cloud/shadow proxy
    use = inv[inv["flag_ok_for_analysis"]]
    win = use[(use["hour"] >= a.hours[0]) & (use["hour"] < a.hours[1])].copy()
    key = ["camera", "day"]

    out = inv.groupby(key).agg(frames=("file", "size"), max_gap_min=("gap_min", "max"))
    out["usable"] = use.groupby(key).size()
    out["window_usable"] = win.groupby(key).size()
    light = inv[inv["bright"] > 0.15].groupby(key)["hour"]
    out["first_light_h"], out["last_light_h"] = light.min(), light.max()
    out["daylight_h"] = out["last_light_h"] - out["first_light_h"]
    w = win.groupby(key)
    out["win_brightness"] = w["bright"].median()
    out["win_contrast"] = w["contrast"].median()
    out["win_frac_saturated"] = w["frac_saturated"].median()
    out["sources"] = use.groupby(key)["image_type"].agg(lambda s: "+".join(sorted(set(s))))
    out = out.reset_index().fillna({"usable": 0, "window_usable": 0})
    out[["usable", "window_usable"]] = out[["usable", "window_usable"]].astype(int)
    out.to_csv(a.out, index=False)

    win["k"] = win.sort_values("timestamp").groupby(key).cumcount()
    sel = win[win["k"] % a.every == 0].drop(columns=["k"]).sort_values(["camera", "timestamp"])
    sel.to_csv(a.frames_out, index=False)

    print(f"{len(out)} camera-days -> {a.out}")
    print(f"days with no usable frame: {int((out.usable == 0).sum())};  days with < 10 window frames: "
          f"{int((out.window_usable < 10).sum())}")
    print(f"\nAnalysis frames ({a.hours[0]:g}:00-{a.hours[1]:g}:00 UTC, every {a.every}th): {len(sel)} "
          f"of {len(use)} usable -> {a.frames_out}")
    tab = sel.groupby(["camera", sel["timestamp"].dt.to_period("M"), "image_type"]).size().rename("frames")
    print(tab.to_string())


# --------------------------------------------------------------------------- #
# quick-look images with pixel grid + camera stability check
# --------------------------------------------------------------------------- #

def cmd_quicklook(a):
    """For each camera and month: the usable midday frame closest to the middle of the month. Writes a
    PNG (mean of the 25 bands, 3x, grid labelled in CUBE pixels - use these coordinates for ROI polygons)
    and measures image shift vs the first picked month (phase correlation on edge images)."""
    inv = pd.read_csv(a.inventory, dtype={"camera": str}, parse_dates=["timestamp"], low_memory=False)
    inv = inv[inv["flag_ok_for_analysis"]].copy()
    inv["hour"] = inv["timestamp"].dt.hour + inv["timestamp"].dt.minute / 60
    inv = inv[(inv["hour"] - 12).abs() <= a.max_hours]
    inv["month"] = inv["timestamp"].dt.month
    outdir = Path(a.outdir); outdir.mkdir(parents=True, exist_ok=True)
    rows = []
    for cam, c in inv.groupby("camera"):
        base = None
        for mth in a.months:
            g = c[c["month"] == mth]
            if g.empty:
                print(f"camera {cam}, month {mth}: no usable midday frame", file=sys.stderr)
                continue
            score = (g["timestamp"].dt.day - 15).abs() + (g["hour"] - 12).abs() / 24
            r = g.loc[score.idxmin()]
            cube, info = load_spectral(r["file"])
            img = cube.astype(np.float32).mean(0)
            lo, hi = np.percentile(img, [1, 99])
            u8 = ((img - lo) / (hi - lo) * 255).clip(0, 255).astype(np.uint8)
            big = cv2.resize(u8, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
            for x in range(0, big.shape[1], 150):
                cv2.line(big, (x, 0), (x, big.shape[0]), 255, 1); cv2.putText(big, str(x // 3), (x + 2, 12), 0, 0.4, 255, 1)
            for y in range(0, big.shape[0], 150):
                cv2.line(big, (0, y), (big.shape[1], y), 255, 1); cv2.putText(big, str(y // 3), (2, y + 12), 0, 0.4, 255, 1)
            png = outdir / f"quicklook_{cam}_{r['timestamp']:%Y%m%d_%H%M%S}_{info['image_type']}.png"
            cv2.imwrite(str(png), big)
            edge = cv2.magnitude(cv2.Sobel(u8.astype(np.float32), cv2.CV_32F, 1, 0),
                                 cv2.Sobel(u8.astype(np.float32), cv2.CV_32F, 0, 1))
            win_ = cv2.createHanningWindow(edge.shape[::-1], cv2.CV_32F)
            if base is None:
                base = edge
                (bx, by), _ = cv2.phaseCorrelate(base, base, win_)  # estimator bias of the method itself
            (dx, dy), resp = cv2.phaseCorrelate(base, edge, win_)
            dx, dy = dx - bx, dy - by
            rows.append({"camera": cam, "month": mth, "timestamp": r["timestamp"], "source": info["image_type"],
                         "shift_dx_px": round(dx, 2), "shift_dy_px": round(dy, 2), "response": round(resp, 2),
                         "file": r["file"], "png": str(png)})
    if not rows:
        print("nothing written"); return
    res = pd.DataFrame(rows)
    res.to_csv(outdir / "quicklook_stability.csv", index=False)
    print(res[["camera", "month", "timestamp", "source", "shift_dx_px", "shift_dy_px", "response"]].to_string(index=False))
    print(f"\nPNGs and quicklook_stability.csv in {outdir}")
    print("Shift is in cube pixels vs the first month of that camera. >2 px = the camera moved, so ROI masks "
          "must be re-registered; low 'response' = the scenes differ too much to measure (check visually).")


# --------------------------------------------------------------------------- #
# camera-motion tracking, ROI drawing, ROI overlay  (ROI masks must follow the camera)
# --------------------------------------------------------------------------- #

def stretch_u8(img: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(img, [1, 99])
    return ((img - lo) / max(hi - lo, 1e-6) * 255).clip(0, 255).astype(np.uint8)


def mean_image(path: str) -> np.ndarray:
    cube, _ = load_spectral(path)
    return cube.astype(np.float32).mean(0)


def edge_image(img: np.ndarray) -> np.ndarray:
    u = stretch_u8(img).astype(np.float32)
    return cv2.magnitude(cv2.Sobel(u, cv2.CV_32F, 1, 0), cv2.Sobel(u, cv2.CV_32F, 0, 1))


def measure_shift(base_edge: np.ndarray, edge: np.ndarray) -> tuple[float, float, float]:
    """(dx, dy, response): how far the CONTENT of `edge` moved relative to `base_edge` (cube pixels)."""
    win = cv2.createHanningWindow(edge.shape[::-1], cv2.CV_32F)
    (bx, by), _ = cv2.phaseCorrelate(base_edge, base_edge, win)  # estimator bias of the method itself
    (dx, dy), resp = cv2.phaseCorrelate(base_edge, edge, win)
    return dx - bx, dy - by, resp


def shift_labels(labels: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """Move a label mask with the image content (whole pixels, nearest neighbour)."""
    dx, dy = int(round(dx)), int(round(dy))
    if dx == 0 and dy == 0:
        return labels
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(labels.astype(np.float32), M, labels.shape[::-1], flags=cv2.INTER_NEAREST,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0).astype(labels.dtype)


def pick_midday(inv: pd.DataFrame, camera: str, date: str | pd.Timestamp, max_hours: float = 1.5):
    """Usable frame of `camera` closest to `date` 12:00 (UTC)."""
    c = inv[(inv["camera"] == camera) & inv["flag_ok_for_analysis"]].copy()
    target = pd.Timestamp(date).normalize() + pd.Timedelta(hours=12)
    c = c[(c["timestamp"] - c["timestamp"].dt.normalize() - pd.Timedelta(hours=12)).abs()
          <= pd.Timedelta(hours=max_hours)]
    if c.empty:
        raise SystemExit(f"no usable midday frame for camera {camera}")
    return c.loc[(c["timestamp"] - target).abs().idxmin()]


def read_inventory(path: str) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"camera": str}, parse_dates=["timestamp"], low_memory=False)


def load_shift_table(path: str) -> dict:
    """track-shift CSV -> {(camera, 'YYYY-MM-DD'): (dx, dy)}. Unreliable days (low response) are
    interpolated in time from reliable neighbours; days with no data get no entry (= no shift)."""
    t = pd.read_csv(path, dtype={"camera": str}, parse_dates=["day"])
    out = {}
    for cam, g in t.groupby("camera"):
        g = g.sort_values("day").set_index("day")
        for col in ("dx", "dy"):
            g.loc[~g["reliable"], col] = np.nan
            g[col] = g[col].interpolate(method="time", limit_direction="both")
        for day, r in g.iterrows():
            if np.isfinite(r["dx"]) and np.isfinite(r["dy"]):
                out[(cam, day.strftime("%Y-%m-%d"))] = (float(r["dx"]), float(r["dy"]))
    return out


# ---------------- track-shift ----------------

_T = {}


def _init_track(base_edge):
    _T["base"] = base_edge


def _track_frame(r: dict) -> dict:
    try:
        dx, dy, resp = measure_shift(_T["base"], edge_image(mean_image(r["file"])))
        return {**r, "dx": round(dx, 2), "dy": round(dy, 2), "response": round(resp, 3), "error": ""}
    except Exception as e:
        return {**r, "dx": np.nan, "dy": np.nan, "response": 0.0, "error": repr(e)}


def cmd_track_shift(a):
    """One midday frame per camera and day -> image shift vs a reference day (edge-based phase
    correlation, in cube pixels). Tells you whether the camera moved and by how much, so ROI masks
    can be moved with it (roi-spectra --shift-table)."""
    inv = read_inventory(a.inventory)
    inv = inv[inv["flag_ok_for_analysis"]].copy()
    inv["hrdiff"] = (inv["timestamp"].dt.hour + inv["timestamp"].dt.minute / 60 - 12).abs()
    inv = inv[inv["hrdiff"] <= a.max_hours]
    inv["day"] = inv["timestamp"].dt.normalize()
    daily = inv.sort_values("hrdiff").drop_duplicates(["camera", "day"]).sort_values(["camera", "day"])
    daily["_k"] = daily.groupby("camera").cumcount()
    daily = daily[daily["_k"] % a.every_days == 0]
    rows = []
    for cam, g in daily.groupby("camera"):
        ref = pick_midday(inv, cam, a.ref_date, a.max_hours)
        print(f"camera {cam}: reference frame {ref['file']}  ({ref['timestamp']})", file=sys.stderr)
        base = edge_image(mean_image(ref["file"]))
        recs = g[["camera", "day", "timestamp", "image_type", "file"]].to_dict("records")
        with ProcessPoolExecutor(max_workers=a.workers, initializer=_init_track, initargs=(base,)) as ex:
            rows += list(ex.map(_track_frame, recs, chunksize=4))
        print(f"  {len(recs)} days measured", file=sys.stderr)
    res = pd.DataFrame(rows)
    res["reliable"] = res["response"] >= a.min_response
    res = res.rename(columns={"image_type": "source"})
    res["month"] = res["day"].dt.to_period("M")
    res["abs_shift"] = res[["dx", "dy"]].abs().max(axis=1)
    print(res.groupby(["camera", "month"]).agg(days=("dx", "size"), dx_med=("dx", "median"), dy_med=("dy", "median"),
                                              max_abs_shift=("abs_shift", "max"), response=("response", "median"),
                                              unreliable=("reliable", lambda s: int((~s).sum()))).round(2).to_string())
    res = res.drop(columns=["month", "abs_shift"])
    res.to_csv(a.out, index=False)
    big = res[(res.dx.abs() > a.warn_px) | (res.dy.abs() > a.warn_px)]
    print(f"\n{len(big)} of {len(res)} days shifted by more than {a.warn_px} px "
          f"({int((~res.reliable).sum())} days have low response and are interpolated).")
    print(f"wrote {a.out}")


# ---------------- ROI editor (interactive) ----------------

def rasterize(polys: dict, shape: tuple[int, int]) -> np.ndarray:
    labels = np.zeros(shape, np.int32)
    for roi, pts in polys.items():
        cv2.fillPoly(labels, [np.round(np.array(pts, np.float32)).astype(np.int32)], int(roi))
    return labels


class RoiEditor:
    """Polygons in CUBE pixel coordinates, displayed at `scale`x."""
    COLORS = [(0, 0, 255), (0, 200, 0), (255, 120, 0), (0, 200, 255), (255, 0, 200), (200, 200, 0)]

    def __init__(self, img: np.ndarray, scale: int = 3, polys: dict | None = None):
        self.base = cv2.cvtColor(cv2.resize(stretch_u8(img), None, fx=scale, fy=scale,
                                            interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
        self.scale, self.shape = scale, img.shape
        self.polys = {int(k): [tuple(p) for p in v] for k, v in (polys or {}).items()}
        self.cur: list[tuple[float, float]] = []

    @property
    def next_id(self) -> int:
        return max(self.polys, default=0) + 1

    def add_point(self, x_disp: int, y_disp: int):
        self.cur.append((x_disp / self.scale, y_disp / self.scale))

    def undo_point(self):
        if self.cur:
            self.cur.pop()

    def close_polygon(self) -> int | None:
        if len(self.cur) < 3:
            return None
        rid = self.next_id
        self.polys[rid] = self.cur
        self.cur = []
        return rid

    def finish(self) -> int | None:
        """Close a polygon that has >= 3 points but was never closed with Enter."""
        return self.close_polygon()

    def delete_last_roi(self):
        if self.polys:
            self.polys.pop(max(self.polys))

    def render(self) -> np.ndarray:
        out = self.base.copy()
        ov = out.copy()
        for rid, pts in self.polys.items():
            c = self.COLORS[(rid - 1) % len(self.COLORS)]
            p = (np.array(pts) * self.scale).astype(np.int32)
            cv2.fillPoly(ov, [p], c)
        out = cv2.addWeighted(ov, 0.35, out, 0.65, 0)
        for rid, pts in self.polys.items():
            c = self.COLORS[(rid - 1) % len(self.COLORS)]
            p = (np.array(pts) * self.scale).astype(np.int32)
            cv2.polylines(out, [p], True, c, 2)
            cv2.putText(out, f"ROI {rid}", tuple(p.mean(0).astype(int)), 0, 0.7, (255, 255, 255), 2)
        if self.cur:
            p = (np.array(self.cur) * self.scale).astype(np.int32)
            cv2.polylines(out, [p], False, (0, 255, 255), 2)
            for q in p:
                cv2.circle(out, tuple(q), 3, (0, 255, 255), -1)
        cv2.putText(out, "click=point  Enter=close ROI  u=undo point  d=delete last ROI  s=save  q/Esc=save+quit",
                    (6, 18), 0, 0.5, (0, 255, 0), 1)
        cv2.putText(out, f"ROIs closed: {len(self.polys)}   points in current polygon: {len(self.cur)}"
                         + ("   <- press Enter to close it" if len(self.cur) >= 3 else ""),
                    (6, 40), 0, 0.55, (0, 255, 255), 1)
        return out

    def save(self, out_npy: str):
        labels = rasterize(self.polys, self.shape)
        np.save(out_npy, labels)
        stem = Path(out_npy).with_suffix("")
        Path(str(stem) + "_polys.json").write_text(json.dumps({str(k): v for k, v in self.polys.items()}, indent=1))
        cv2.imwrite(str(stem) + "_overlay.png", self.render())
        tbl = Path(str(stem).replace("labels", "roi") + ".csv")
        if not tbl.exists():
            pd.DataFrame({"roi_id": sorted(self.polys), "array_id": "", "treatment": ""}).to_csv(tbl, index=False)
        return labels, tbl


def cmd_draw_rois(a):
    """Click polygons on a midday frame (the same reference frame track-shift uses). Needs a desktop
    session (OpenCV window). Writes labels_<camera>.npy, *_polys.json, *_overlay.png, roi_<camera>.csv."""
    if a.frame:
        path = a.frame
    else:
        inv = read_inventory(a.inventory)
        r = pick_midday(inv, a.camera, a.ref_date)
        path = r["file"]
        print(f"frame: {path}  ({r['timestamp']})")
    img = mean_image(path)
    polys = json.loads(Path(a.load).read_text()) if a.load else None
    ed = RoiEditor(img, a.scale, polys)
    win = f"ROIs camera {a.camera or ''}  (towers, sky, deep shadow: avoid)"
    cv2.namedWindow(win, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(win, lambda ev, x, y, fl, pr: ed.add_point(x, y) if ev == cv2.EVENT_LBUTTONDOWN else None)
    while True:
        cv2.imshow(win, ed.render())
        k = cv2.waitKey(30) & 0xFF
        if k in (13, ord("n")):
            rid = ed.close_polygon()
            print(f"ROI {rid} closed" if rid else "need at least 3 points")
        elif k == ord("u"):
            ed.undo_point()
        elif k == ord("d"):
            ed.delete_last_roi()
        elif k == ord("s"):
            if ed.polys:
                ed.save(a.out); print("saved", a.out, f"({len(ed.polys)} ROIs)")
            else:
                print("nothing saved: no ROI is closed yet (click >= 3 points, then press Enter in the window)")
        elif k in (ord("q"), 27):
            break
    cv2.destroyAllWindows()
    auto = ed.finish()
    if auto:
        print(f"ROI {auto} was not closed - closed automatically")
    if not ed.polys:
        sys.exit("No ROI was drawn, so NOTHING was saved. Click at least 3 points around a crown, press Enter "
                 "(in the picture window) to close it, then press q.")
    labels, tbl = ed.save(a.out)
    print(f"{len(ed.polys)} ROIs -> {a.out}\nfill in array_id / treatment in {tbl}")


# ---------------- automatic ROIs ----------------

def structure_mask(img: np.ndarray, dark_ratio: float = 0.70, bright_ratio: float = 1.35,
                   dim_ratio: float = 0.85, grow: int = 7) -> np.ndarray:
    """True where the scene is NOT plain canopy: dark poles/boxes/deep shadow, bright metal arms, and dim
    lattice towers. Judged against the local and global brightness of the frame, so it works at any
    exposure. Grown by `grow` px so mask edges and camera jitter do not leak structure into an ROI."""
    g1 = cv2.GaussianBlur(img, (0, 0), 1.0)
    loc = cv2.GaussianBlur(g1, (0, 0), 12)
    st = ((g1 < dark_ratio * loc) | (g1 > bright_ratio * loc)).astype(np.uint8)
    st = cv2.morphologyEx(st, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) > 0
    dim = cv2.GaussianBlur(img, (0, 0), 5) < dim_ratio * np.median(img)
    st = (st | dim).astype(np.uint8)
    return cv2.dilate(st, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow))) > 0


def make_tile_labels(img: np.ndarray, tile: int = 24, min_valid: float = 0.65, margin: int = 6):
    """Regular grid of tiles; each ROI = tile AND canopy pixels. Returns (labels, table)."""
    st = structure_mask(img)
    valid = ~st
    valid[:margin] = valid[-margin:] = False        # keep clear of the border (camera shifts of a few px)
    valid[:, :margin] = valid[:, -margin:] = False
    H, W = img.shape
    labels = np.zeros((H, W), np.int32)
    rows, rid = [], 0
    for r in range(0, H - tile + 1, tile):
        for c in range(0, W - tile + 1, tile):
            v = valid[r:r + tile, c:c + tile]
            if v.mean() < min_valid:
                continue
            rid += 1
            labels[r:r + tile, c:c + tile][v] = rid
            rows.append({"roi_id": rid, "tile_row": r // tile, "tile_col": c // tile,
                         "cx": c + tile // 2, "cy": r + tile // 2, "valid_frac": round(float(v.mean()), 3),
                         "n_pixels_ref": int(v.sum())})
    return labels, pd.DataFrame(rows)


def cmd_auto_rois(a):
    """No clicking. Builds a clean reference image (median of several midday frames around --ref-date,
    each aligned to the reference frame), removes towers/poles/shadow, and tiles the remaining canopy.
    Each tile is one ROI. Tiles are fixed image regions (NOT tree species or treatment arrays): array_id and
    treatment are left as 'unlabelled'. When the array layout is known, edit roi_<camera>.csv and join it to the
    spectra on (camera, roi_id) - no need to re-extract the spectra."""
    inv = read_inventory(a.inventory)
    ref = pick_midday(inv, a.camera, a.ref_date, a.max_hours)
    c = inv[(inv["camera"] == a.camera) & inv["flag_ok_for_analysis"]].copy()
    c = c[(c["timestamp"].dt.normalize() - ref["timestamp"].normalize()).abs() <= pd.Timedelta(days=a.days)]
    c["hrdiff"] = (c["timestamp"].dt.hour + c["timestamp"].dt.minute / 60 - 12).abs()
    c = c[c["hrdiff"] <= a.max_hours]
    c["day"] = c["timestamp"].dt.normalize()
    c = c.sort_values("hrdiff").drop_duplicates("day").sort_values("timestamp")  # one frame per day, nearest noon
    c = c.iloc[np.unique(np.linspace(0, len(c) - 1, min(a.n_frames, len(c))).round().astype(int))]
    base_img = mean_image(ref["file"])
    base_edge = edge_image(base_img)
    stack = []
    for f in c["file"]:
        im = mean_image(f)
        dx, dy, resp = measure_shift(base_edge, edge_image(im))
        if resp >= 0.3:  # align to the reference frame before taking the median
            im = cv2.warpAffine(im, np.float32([[1, 0, -dx], [0, 1, -dy]]), im.shape[::-1],
                                flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        stack.append(im)
    img = np.median(np.stack(stack), axis=0).astype(np.float32)
    labels, tbl = make_tile_labels(img, a.tile, a.min_valid, a.margin)
    if labels.max() == 0:
        sys.exit("auto-rois found no canopy tiles (try a smaller --tile or --min-valid 0.5)")
    out = Path(a.out)
    np.save(out, labels)
    tbl["array_id"] = "unlabelled"
    tbl["treatment"] = "unlabelled"
    tbl_path = Path(str(out.with_suffix("")).replace("labels", "roi") + ".csv")
    tbl[["roi_id", "array_id", "treatment"] + [c for c in tbl.columns if c not in ("roi_id", "array_id", "treatment")]] \
        .to_csv(tbl_path, index=False)
    # overlay for a quick visual check
    u = cv2.cvtColor(cv2.resize(stretch_u8(img), None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
    big = cv2.resize(labels.astype(np.float32), None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
    rng = np.random.default_rng(1)
    ov = u.copy()
    for i in range(1, int(labels.max()) + 1):
        ov[big == i] = (0.45 * ov[big == i] + 0.55 * rng.integers(60, 255, 3)).astype(np.uint8)
    cv2.imwrite(str(out.with_suffix("")) + "_overlay.png", ov)
    print(f"camera {a.camera}: {len(stack)} frames -> reference image; {int(labels.max())} tile ROIs "
          f"({tile_info(a.tile, img.shape)}) -> {out}")
    print(f"ROI table (array_id/treatment = 'unlabelled'): {tbl_path}\noverlay: {str(out.with_suffix('')) + '_overlay.png'}")


def tile_info(tile: int, shape) -> str:
    return f"{tile}x{tile} cube px tiles on a {shape[0]}x{shape[1]} grid"


def cmd_overlay_rois(a):
    """Draw the ROI outlines on one midday frame per month so you can SEE whether they still sit on the
    right trees. With --shift-table the outlines are moved by the measured camera shift."""
    inv = read_inventory(a.inventory)
    labels = np.load(a.labels)
    shifts = load_shift_table(a.shift_table) if a.shift_table else {}
    Path(a.outdir).mkdir(parents=True, exist_ok=True)
    for m in a.months:
        r = pick_midday(inv, a.camera, f"2026-{m:02d}-15")
        day = r["timestamp"].strftime("%Y-%m-%d")
        dx, dy = shifts.get((a.camera, day), (0.0, 0.0))
        lab = shift_labels(labels, dx, dy)
        img = cv2.cvtColor(cv2.resize(stretch_u8(mean_image(r["file"])), None, fx=3, fy=3,
                                      interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
        for roi in np.unique(lab[lab > 0]):
            cs, _ = cv2.findContours((lab == roi).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                cv2.polylines(img, [c * 3], True, (0, 0, 255), 2)
            ys, xs = np.nonzero(lab == roi)
            cv2.putText(img, str(int(roi)), (int(xs.mean() * 3), int(ys.mean() * 3)), 0, 0.8, (0, 255, 255), 2)
        cv2.putText(img, f"{a.camera} {r['timestamp']}  shift=({dx:+.1f},{dy:+.1f})", (6, 18), 0, 0.55, (0, 255, 0), 1)
        png = Path(a.outdir) / f"overlay_{a.camera}_{r['timestamp']:%Y%m%d}.png"
        cv2.imwrite(str(png), img)
        print(png)


def cmd_merge_csv(a):
    """Concatenate CSV files matching a glob pattern (e.g. the per-camera, per-month spectra files)."""
    import glob
    files = sorted(glob.glob(a.pattern))
    if not files:
        sys.exit(f"no files match {a.pattern}")
    parts = []
    for f in files:
        try:
            p = pd.read_csv(f, dtype={"camera": str}, low_memory=False)
        except pd.errors.EmptyDataError:
            p = pd.DataFrame()
        if p.empty:
            print(f"skipping empty file: {f}", file=sys.stderr)
        else:
            parts.append(p)
    if not parts:
        sys.exit("all matching files are empty (draw ROIs and re-run roi-spectra)")
    df = pd.concat(parts, ignore_index=True)
    if "timestamp" in df.columns:
        df = df.sort_values([c for c in ("camera", "timestamp", "roi_id") if c in df.columns])
    df.to_csv(a.out, index=False)
    print(f"{len(files)} files, {len(df)} rows -> {a.out}")


def cmd_label_info(a):
    """Print the ROIs in a labels file; exit code 1 if there are none (used by the runner)."""
    lab = np.load(a.labels)
    ids = [int(i) for i in np.unique(lab[lab > 0])]
    if not ids:
        print(f"{a.labels}: EMPTY (no ROI)")
        sys.exit(1)
    print(f"{a.labels}: {len(ids)} ROIs " + ", ".join(f"{i}={int((lab == i).sum())}px" for i in ids))


# --------------------------------------------------------------------------- #
# tile QC + compact daily dataset
# --------------------------------------------------------------------------- #

def cmd_tile_qc(a):
    """Judge every ROI tile from the spectra file itself and build an analysis-ready table.
    A tile is GOOD if (1) it produced spectra on >= --min-cover of the frames (sky/saturated tiles drop out of
    most frames because too few valid pixels remain) and (2) it keeps >= --min-ret of its reference pixels
    (median over frames). Output: tile_qc.csv (verdict per tile) and spectra_daily.csv (one row per camera,
    tile and day: median over the day's frames of each band, plus the spectral SHAPE = band / mean of bands,
    which removes overall brightness/exposure)."""
    d = pd.read_csv(a.spectra, dtype={"camera": str}, parse_dates=["timestamp"], low_memory=False)
    d = d[d["roi_id"] != -1].copy()
    d["retention"] = d["n_pixels"] / d["n_pixels_ref"]
    nfr = d.groupby("camera")["file"].nunique()
    q = d.groupby(["camera", "roi_id"]).agg(frames=("file", "nunique"), retention=("retention", "median"),
                                           cx=("cx", "first"), cy=("cy", "first")).reset_index()
    q["coverage"] = q["frames"] / q["camera"].map(nfr)
    q["good"] = (q["coverage"] >= a.min_cover) & (q["retention"] >= a.min_ret)
    q["reason"] = np.where(q["good"], "", np.where(q["coverage"] < a.min_cover, "low coverage (sky/clipped?)",
                                                   "low pixel retention"))
    q.round(3).to_csv(a.qc_out, index=False)
    print(q.groupby("camera")["good"].agg(kept="sum", total="size").to_string())
    print("dropped tiles:\n" + q[~q.good][["camera", "roi_id", "cx", "cy", "coverage", "retention", "reason"]]
          .round(2).to_string(index=False))

    d = d.merge(q[q.good][["camera", "roi_id"]], on=["camera", "roi_id"])
    med = [f"med_b{i:02d}" for i in range(N_BANDS)]
    X = d[med].to_numpy(float)
    d["brightness"] = X.mean(1)
    for i, c in enumerate(med):
        d[f"shape_b{i:02d}"] = X[:, i] / d["brightness"]
    d["day"] = d["timestamp"].dt.normalize()
    shape = [f"shape_b{i:02d}" for i in range(N_BANDS)]
    keep_meta = [c for c in ("array_id", "treatment", "tile_row", "tile_col", "cx", "cy") if c in d.columns]
    agg = {c: "median" for c in med + shape + ["brightness"]}
    agg.update({"file": "nunique", "source": lambda s: "+".join(sorted(set(s)))})
    agg.update({c: "first" for c in keep_meta})
    daily = d.groupby(["camera", "roi_id", "day"]).agg(agg).rename(columns={"file": "n_frames"}).reset_index()
    daily.to_csv(a.daily_out, index=False)
    print(f"\n{len(daily)} rows (camera x tile x day) -> {a.daily_out}")
    print(f"tile QC -> {a.qc_out}")


def cmd_rebase_paths(a):
    """After moving the project to another PC/folder: re-point the 'file' column of the given CSVs (inventory,
    analysis_frames, camera_shift ...) to --data-dir. Everything from the 'Dataset NNN' folder onward is kept.
    Idempotent. A .bak copy is written once."""
    import shutil
    new = a.data_dir.rstrip("\\/")
    sep = "\\" if "\\" in new else "/"
    rx = re.compile(r"^.*?[\\/](Dataset[ _-]*\d+[\\/].*)$", re.I)
    for f in a.csvs:
        df = pd.read_csv(f, dtype=str, keep_default_na=False, low_memory=False)
        if "file" not in df.columns:
            print(f"{f}: no 'file' column, skipped"); continue
        def fix(p):
            m = rx.match(p)
            return p if not m else new + sep + re.sub(r"[\\/]", lambda _: sep, m.group(1))
        out = df["file"].map(fix)
        changed = int((out != df["file"]).sum())
        if not Path(str(f) + ".bak").exists():
            shutil.copy(f, str(f) + ".bak")
        df["file"] = out
        df.to_csv(f, index=False)
        sample = out[out != ""].head(200)
        found = sum(Path(p).exists() for p in sample)
        print(f"{f}: {changed} of {len(df)} paths re-pointed; {found}/{len(sample)} sampled files exist at the new location")
        if len(sample) and found == 0:
            print("  WARNING: none of the sampled files exist - check --data-dir (it must contain the 'Dataset 245' / 'Dataset 246' folders)")


# --------------------------------------------------------------------------- #
# band map
# --------------------------------------------------------------------------- #

NOMINAL_WL = [665, 678, 691, 704, 717, 730, 742, 755, 768, 781, 794, 807, 820,
              833, 846, 859, 872, 885, 897, 910, 923, 936, 949, 962, 975]


def cmd_make_band_map(a):
    """Band list from BIFOR_Final_Indices_Reference.docx: B00 665 ... B24 975 nm (12.9 nm spacing).
    ASSUMPTION: cube band index i == B(i). Data check on the 2026 frames: band correlations are strongly
    structured along the index (Spearman -0.61), and the early-to-late-season change profile is far smoother
    in this order than in 99.9% of random orders (roughness 0.12 vs random median 1.10); the 923-975 nm bands fall
    and the 730-846 nm bands rise with leaf-out, as expected. Confirm with the sensor's filter file."""
    Path(a.out).write_text(json.dumps(
        {"_status": "B00..B24 from BIFOR_Final_Indices_Reference.docx; assumes cube band index i = B(i). "
                    "Supported by the data (see script docstring) but confirm against the sensor filter map.",
         "wavelengths_nm": NOMINAL_WL}, indent=2))
    print(f"wrote {a.out}")


def load_band_map(path: str) -> np.ndarray:
    wl = np.array(json.loads(Path(path).read_text())["wavelengths_nm"], float)
    assert wl.size == N_BANDS, "band map must have 25 entries"
    return wl


# --------------------------------------------------------------------------- #
# cube
# --------------------------------------------------------------------------- #

def cmd_cube(a):
    try:
        cube, info = load_spectral(a.image)
    except NotSpectral as e:
        sys.exit(f"Skipped: {e}")
    meta = {"source_image_type": info["image_type"], "bit_shift": info["bit_shift"], "registered": False}
    if a.register:
        shifts = estimate_band_shifts(cube, a.ref_band)
        cube = register_bands(cube, shifts)
        meta.update(registered=True, ref_band=a.ref_band, shifts_dxdy=shifts.tolist())
    else:
        cube = cube.astype(np.float32)
    if a.dark:
        cube = calibrate(cube, dark=np.load(a.dark), white=np.load(a.white) if a.white else None,
                         white_reflectance=a.white_reflectance)
        meta["calibrated"] = bool(a.white)
    np.save(a.out, cube)
    Path(a.out).with_suffix(".json").write_text(json.dumps(meta, indent=2))
    print(f"cube {cube.shape} {cube.dtype} (source: {info['image_type']}) -> {a.out}")


# --------------------------------------------------------------------------- #
# ROI spectra
# --------------------------------------------------------------------------- #

def auto_mask(cube: np.ndarray, dark_pct: float = 25.0, sat_frac: float = 0.98) -> np.ndarray:
    """Valid-pixel mask: drops towers/deep shadow (dark) and clipped pixels."""
    mean = cube.mean(0)
    full = 1023.0 if cube.max() > 1.5 else np.inf
    valid = mean > dark_pct / 100 * np.median(mean)
    valid &= (cube.max(0) < sat_frac * full)
    return valid


_G = {}


def _init_roi(labels, roi_meta, register, min_pixels, shifts=None):
    _G.update(labels=labels, roi_meta=roi_meta, register=register, min_pixels=min_pixels, shifts=shifts or {})


def _roi_frame(fr: dict) -> list[dict]:
    labels, roi_meta = _G["labels"], _G["roi_meta"]
    day = pd.Timestamp(fr["timestamp"]).strftime("%Y-%m-%d")
    dx, dy = _G["shifts"].get((str(fr["camera"]), day), (0.0, 0.0))
    labels = shift_labels(labels, dx, dy)  # ROI masks follow the camera movement
    try:
        cube, info = load_spectral(fr["file"])  # works for mosaic AND cube files, any naming
        cube = cube.astype(np.float32)
        if cube.shape[1:] != labels.shape:
            raise ValueError(f"cube {cube.shape[1:]} != label mask {labels.shape}")
        if _G["register"]:
            cube = register_bands(cube, estimate_band_shifts(cube))
    except Exception as e:
        return [{"file": fr["file"], "roi_id": -1, "error": repr(e)}]
    valid = auto_mask(cube) & (labels > 0)
    # group the valid pixels of every ROI in one sort instead of one full-image mask per ROI (100+ ROIs)
    lab = np.where(valid, labels, 0).ravel()
    order = np.argsort(lab, kind="stable")
    sl = lab[order]
    ids = np.unique(sl)
    ids = ids[ids > 0]
    left, right = np.searchsorted(sl, ids, "left"), np.searchsorted(sl, ids, "right")
    flat = cube.reshape(cube.shape[0], -1)
    out = []
    for roi, lo_, hi_ in zip(ids, left, right):
        if hi_ - lo_ < _G["min_pixels"]:
            continue
        px = flat[:, order[lo_:hi_]]
        q1, med, q3 = np.percentile(px, [25, 50, 75], axis=1)
        rec = {"file": fr["file"], "camera": fr["camera"], "timestamp": fr["timestamp"],
               "source": info["image_type"], "roi_id": int(roi), "n_pixels": int(hi_ - lo_),
               "mask_shift_dx": dx, "mask_shift_dy": dy}
        if roi_meta is not None and roi in roi_meta.index:
            rec.update(roi_meta.loc[roi].to_dict())
        rec.update({f"med_b{b:02d}": med[b] for b in range(N_BANDS)})
        rec.update({f"iqr_b{b:02d}": q3[b] - q1[b] for b in range(N_BANDS)})
        out.append(rec)
    return out


def cmd_roi_spectra(a):
    """Label image (.npy/.png, 0 = background) at CUBE resolution (217x409), one per camera.
    Uses every frame with flag_ok_for_analysis (one primary spectral image per timestamp,
    regardless of file naming). Parallel over frames; --resume skips finished files."""
    labels = np.load(a.labels) if a.labels.endswith(".npy") else cv2.imread(a.labels, cv2.IMREAD_UNCHANGED)
    if not (labels > 0).any():
        sys.exit(f"{a.labels} contains NO ROI (all zeros). Draw ROIs first: draw-rois ... --out {a.labels}")
    roi_meta = pd.read_csv(a.roi_table).set_index("roi_id") if a.roi_table else None
    inv = pd.read_csv(a.inventory, dtype={"camera": str})
    inv = inv[inv["flag_ok_for_analysis"]]
    if a.camera:
        inv = inv[inv["camera"] == a.camera]
    if a.month:
        inv = inv[inv["timestamp"].astype(str).str.startswith(a.month)]
    rows = []
    if a.resume and Path(a.out).exists():
        try:
            rows = pd.read_csv(a.out, dtype={"camera": str}, low_memory=False).to_dict("records")
        except pd.errors.EmptyDataError:
            rows = []  # leftover empty file from a run with an empty mask
        inv = inv[~inv["file"].isin({r["file"] for r in rows})]
    recs = inv.to_dict("records")
    shifts = load_shift_table(a.shift_table) if a.shift_table else {}
    print(f"{len(recs)} frames to process" + (f" (masks shifted per day from {a.shift_table})" if shifts else ""),
          file=sys.stderr)
    with ProcessPoolExecutor(max_workers=a.workers, initializer=_init_roi,
                             initargs=(labels, roi_meta, a.register, a.min_pixels, shifts)) as ex:
        for i in range(0, len(recs), a.chunk):
            for out in ex.map(_roi_frame, recs[i:i + a.chunk], chunksize=4):
                rows += out
            if rows:
                pd.DataFrame(rows).to_csv(a.out, index=False)  # checkpoint
            print(f"  {min(i + a.chunk, len(recs))}/{len(recs)}", file=sys.stderr, flush=True)
    if not rows:
        print("WARNING: 0 records - no ROI had enough valid pixels (see --min-pixels) or there were no frames. "
              f"{a.out} was not written.")
        return
    n_err = sum(1 for r in rows if r.get("roi_id") == -1)
    print(f"{len(rows)} records -> {a.out}" + (f"  ({n_err} frames failed, see 'error' column)" if n_err else ""))


# --------------------------------------------------------------------------- #
# vegetation indices (sensor-valid, 665-975 nm only)
# --------------------------------------------------------------------------- #

def make_R(df: pd.DataFrame, wl: np.ndarray):
    """R(nm): column of the band whose centre is nearest to nm (the document's 'nearest real band centre')."""
    def R(nm: float) -> pd.Series:
        b = int(np.argmin(np.abs(wl - nm)))
        return df[f"med_b{b:02d}"]
    return R


def compute_indices(df: pd.DataFrame, wl: np.ndarray) -> pd.DataFrame:
    """The 35-index BIFOR catalogue (BIFOR_Final_Indices_Reference.docx). `df` holds band columns med_bXX
    already on a reflectance-like scale (see cmd_indices)."""
    R = make_R(df, wl)
    nd = lambda a, b: (a - b) / (a + b)
    o = pd.DataFrame(index=df.index)
    # --- chlorophyll & nitrogen
    o["CIre"] = R(755) / R(717) - 1
    o["MTCI"] = (R(755) - R(704)) / (R(704) - R(678))
    o["NDRE"] = nd(R(794), R(717))
    o["IRECI"] = (R(781) - R(665)) / (R(704) / R(742))
    o["S2REP"] = 704 + 35 * (((R(781) + R(665)) / 2) - R(704)) / (R(742) - R(704))
    o["REP_LE"] = 704 + 40 * (((R(665) + R(781)) / 2) - R(704)) / (R(742) - R(704))
    # REP-extrap (Cho & Skidmore 2006): tangent lines of the first derivative on the far-red (678, 704 nm) and
    # NIR (730, 755 nm) flanks; REP = wavelength where they intersect. Derivatives by central differences.
    def D(nm):
        i = int(np.argmin(np.abs(wl - nm)))
        return (df[f"med_b{i + 1:02d}"] - df[f"med_b{i - 1:02d}"]) / (wl[i + 1] - wl[i - 1])
    l1, l2, l3, l4 = (wl[int(np.argmin(np.abs(wl - x)))] for x in (678, 704, 730, 755))
    m1, m2 = (D(704) - D(678)) / (l2 - l1), (D(755) - D(730)) / (l4 - l3)
    o["REP_extrap"] = ((D(730) - m2 * l3) - (D(678) - m1 * l1)) / (m1 - m2)
    o["Maccioni"] = (R(781) - R(704)) / (R(781) - R(678))
    o["SR705"] = R(755) / R(717)
    o["ND705"] = nd(R(755), R(717))
    o["VOG1"] = R(742) / R(717)
    o["VOG2"] = (R(730) - R(742)) / (R(717) + R(730))
    o["NDI_704_665"] = nd(R(704), R(665))
    # REAI / Red-edge dr: sum of first differences (R(l+dl)-R(l))/dl over 665-768 nm
    i0, i1 = int(np.argmin(np.abs(wl - 665))), int(np.argmin(np.abs(wl - 768)))
    o["REAI"] = sum((df[f"med_b{i + 1:02d}"] - df[f"med_b{i:02d}"]) / (wl[i + 1] - wl[i]) for i in range(i0, i1))
    o["Rededge_dr"] = o["REAI"]
    # --- photosynthesis / GPP
    ndvi = nd(R(794), R(665))
    o["NDVI"] = ndvi
    o["NIRv"] = ndvi * R(794)
    o["kNDVI"] = np.tanh(ndvi ** 2)
    o["EVI2"] = 2.5 * (R(794) - R(665)) / (R(794) + 2.4 * R(665) + 1)
    o["FCVI"] = R(794) - (R(665) + R(794)) / 2
    o["SCCCI"] = o["NDRE"] / ndvi
    o["R755"], o["R936"] = R(755), R(936)  # Serbin et al. 2012 two-band regression predictors (not an index)
    o["RVI_SR"] = R(794) / R(665)
    o["RDVI"] = (R(794) - R(665)) / np.sqrt(R(794) + R(665))  # published form; see note in the reference doc
    # --- canopy structure / biomass
    o["TTVI"] = 0.5 * np.abs(43 * (R(859) - R(742)) - 125 * (R(781) - R(742)))
    nb = [f"med_b{i:02d}" for i in range(int(np.argmin(np.abs(wl - 665))), int(np.argmin(np.abs(wl - 781))) + 1)]
    seg = df[nb]
    o["NAOC"] = 1 - seg.mean(axis=1) / seg.max(axis=1)  # area over the curve, 665-781 nm, normalised by Rmax
    o["ISI"] = R(975) - R(755)
    # --- stress
    o["RVSI"] = (R(717) + R(755)) / 2 - R(742)
    o["REDSI"] = (40 * (R(781) - R(665)) - 118 * (R(704) - R(665))) / (2 * R(665))
    o["MRESRI"] = (R(755) - R(730)) / (R(755) + R(730) - 2 * R(717))
    o["WI_WBI"] = R(897) / R(962)
    o["Ctr2"] = R(691) / R(755)
    o["Ctr4"] = R(704) / R(755)
    o["Ctr5"] = R(691) / R(665)
    o["NDI45"] = nd(R(755), R(717))
    return o.replace([np.inf, -np.inf], np.nan)


def cmd_indices(a):
    """Vegetation indices from per-frame spectra OR the daily table (tile-qc output).
    Band values must be on a reflectance-like scale. Raw counts are NOT reflectance (the sensor's per-band
    response and the illumination spectrum are in them), so two modes:
      default      : R = counts / 1023   ('count fraction' - absolute index values are NOT comparable with literature)
      --relative-ref START END : R = ref_reflectance * counts / (median counts of the SAME band, same camera, in
                     the reference window). The constant per-band response cancels, so values are 'relative to
                     the reference period' (reference ~ a flat spectrum) - use for TRENDS, not absolute values."""
    df = pd.read_csv(a.spectra, dtype={"camera": str}, low_memory=False)
    for c in ("timestamp", "day"):
        if c in df.columns:
            df[c] = pd.to_datetime(df[c])
    df = df[df["roi_id"] != -1].copy()
    wl = load_band_map(a.band_map)
    bands = [f"med_b{i:02d}" for i in range(N_BANDS)]
    when = "day" if "day" in df.columns else "timestamp"
    if a.relative_ref:
        s0, s1 = pd.Timestamp(a.relative_ref[0]), pd.Timestamp(a.relative_ref[1])
        ref = df[(df[when] >= s0) & (df[when] <= s1)].groupby("camera")[bands].median()
        if ref.empty:
            sys.exit("reference window contains no rows")
        for cam, g in df.groupby("camera"):
            df.loc[g.index, bands] = a.ref_reflectance * g[bands].to_numpy(float) / ref.loc[cam].to_numpy(float)
        mode = f"relative to {a.relative_ref[0]}..{a.relative_ref[1]} (flat reference reflectance {a.ref_reflectance})"
    else:
        df[bands] = df[bands].to_numpy(float) / 1023.0
        mode = "counts/1023 (uncalibrated)"
    keep = [c for c in df.columns if not c.startswith(("med_b", "iqr_b", "shape_b"))]
    res = pd.concat([df[keep], compute_indices(df, wl)], axis=1)
    res.to_csv(a.out, index=False)
    print(f"{len(res)} rows, {res.shape[1] - len(keep)} index columns [{mode}] -> {a.out}")
    print("NOTE: values are valid for trends only; absolute values need dark/white reference calibration.")
    if a.relative_ref:
        print("CAUTION (relative mode): the reference period is treated as a flat spectrum, so indices built from a ratio\n"
              "of DIFFERENCES have a near-zero denominator and are unreliable: MTCI, Maccioni, IRECI, S2REP, REP_LE,\n"
              "REP_extrap, REDSI, MRESRI, TTVI. They need real reflectance (dark/white reference frames).\n"
              "Trustworthy for trends: WI_WBI, NDRE, NDVI, CIre, SR705, ND705/NDI45, VOG1, RVI_SR, EVI2, RDVI, Ctr2/4/5, ...")


# --------------------------------------------------------------------------- #
# phenology: shared (camera-wide) curve vs tile-specific differences
# --------------------------------------------------------------------------- #

def _hockey_stick(t: np.ndarray, y: np.ndarray, lo: int, hi: int):
    """Flat baseline, then a linear rise from day `tb`: y = a + b*max(0, t - tb). Grid search over tb in [lo, hi].
    Returns (tb, slope b, gain = 1 - SSE/SSE_flat)."""
    sse_flat = float(((y - y.mean()) ** 2).sum())
    best = (np.inf, lo, 0.0)
    for tb in range(lo, hi + 1):
        X = np.c_[np.ones_like(t), np.clip(t - tb, 0, None)]
        coef = np.linalg.lstsq(X, y, rcond=None)[0]
        sse = float(((y - X @ coef) ** 2).sum())
        if sse < best[0]:
            best = (sse, tb, float(coef[1]))
    return best[1], best[2], (1 - best[0] / sse_flat) if sse_flat > 0 else 0.0


def cmd_phenology(a):
    """Splits every index into (1) the CAMERA-WIDE curve (median over tiles) - shared by the whole scene, so it
    mixes canopy change with sky/illumination/exposure and cannot be separated without weather or a reference
    target - and (2) TILE-SPECIFIC differences (tile minus camera curve), which a shared atmospheric/illumination effect
    cancels out of. For each tile: onset of the late-spring rise (hockey-stick change point), rise slope, total
    amplitude, and the slope anomaly in standard deviations (z>0 = rises faster than the scene)."""
    d = pd.read_csv(a.indices, dtype={"camera": str}, parse_dates=["day"])
    base = pd.Timestamp("2026-01-01")
    lo = int((pd.Timestamp(a.onset_from) - base).days)
    hi = int((pd.Timestamp(a.onset_to) - base).days)
    rows, commons = [], []
    for k in a.indices_list:
        if k not in d.columns:
            print(f"index {k} not found, skipped", file=sys.stderr)
            continue
        for cam, g in d.groupby("camera"):
            P = g.pivot(index="day", columns="roi_id", values=k).sort_index()
            P = P.rolling(a.smooth, min_periods=max(2, a.smooth // 2), center=True).median()[a.start:]
            common = P.median(axis=1)
            t_all = (common.index - base).days.to_numpy(float)
            tb, b, gain = _hockey_stick(t_all[common.notna().values], common.dropna().to_numpy(float), lo, hi)
            commons.append({"index": k, "camera": cam, "onset_date": (base + pd.Timedelta(days=tb)).date(),
                            "onset_doy": tb + 1, "slope_per_day": b, "gain": gain,
                            "start_level": float(common[a.start:a.ref_end].median()),
                            "end_level": float(common.iloc[-14:].median())})
            R = P.sub(common, axis=0)
            late = R[a.late_start:]
            tl = (late.index - base).days.to_numpy(float)
            meta = g.drop_duplicates("roi_id").set_index("roi_id")
            for t in P.columns:
                ok = late[t].notna().values
                if ok.sum() < 10 or P[t].notna().sum() < 40:
                    continue
                slope_anom = float(np.polyfit(tl[ok], late[t].to_numpy(float)[ok], 1)[0])
                s = P[t].dropna()
                tb_t, b_t, gain_t = _hockey_stick((s.index - base).days.to_numpy(float), s.to_numpy(float), lo, hi)
                rows.append({"index": k, "camera": cam, "roi_id": int(t), "cx": meta.loc[t, "cx"], "cy": meta.loc[t, "cy"],
                             "array_id": meta.loc[t, "array_id"] if "array_id" in meta else "",
                             "treatment": meta.loc[t, "treatment"] if "treatment" in meta else "",
                             "onset_doy": tb_t + 1, "rise_slope_per_day": b_t, "fit_gain": gain_t,
                             "amplitude": float(s.iloc[-14:].median() - s[a.start:a.ref_end].median()),
                             "slope_anomaly": slope_anom})
    res = pd.DataFrame(rows)
    res["slope_anomaly_z"] = res.groupby(["index", "camera"])["slope_anomaly"].transform(lambda x: (x - x.mean()) / x.std())
    res.round(5).to_csv(a.out, index=False)
    cm = pd.DataFrame(commons)
    cm.round(5).to_csv(str(Path(a.out).with_name(Path(a.out).stem + "_camera_curve.csv")), index=False)
    print("CAMERA-WIDE curve (shared by all tiles; includes sky/illumination effects):")
    print(cm.round(4).to_string(index=False))
    print("\nTILE-SPECIFIC spread of the rise (slope anomaly vs the camera curve), per index and camera:")
    print(res.groupby(["index", "camera"]).agg(tiles=("roi_id", "size"), onset_doy_med=("onset_doy", "median"),
                                              onset_doy_iqr=("onset_doy", lambda x: x.quantile(.75) - x.quantile(.25)),
                                              anomaly_sd=("slope_anomaly", "std")).round(5).to_string())
    print(f"\nwrote {a.out}")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed - figures skipped (pip install matplotlib)")
        return
    Path(a.figdir).mkdir(parents=True, exist_ok=True)
    for k in a.indices_list:
        sub = res[res["index"] == k]
        if sub.empty:
            continue
        fig, ax = plt.subplots(2, 3, figsize=(17, 7.5), gridspec_kw={"width_ratios": [1.3, 1.3, 1.3]})
        for r, cam in enumerate(sorted(sub.camera.unique())):
            g = d[d.camera == cam]
            P = g.pivot(index="day", columns="roi_id", values=k).sort_index().rolling(a.smooth, min_periods=2, center=True).median()
            ax[r, 0].fill_between(P.index, P.quantile(.25, axis=1), P.quantile(.75, axis=1), alpha=.3, label="tiles 25-75%")
            ax[r, 0].plot(P.index, P.median(axis=1), lw=2, label="camera-wide median")
            ax[r, 0].set_title(f"{k}  camera {cam}: shared curve"); ax[r, 0].legend(fontsize=8); ax[r, 0].tick_params(axis="x", rotation=30)
            s2 = sub[sub.camera == cam]
            for c_i, (col, ttl, cmap, sym) in enumerate([("slope_anomaly_z", "tile-specific: rise vs scene (z)", "RdBu_r", True),
                                                          ("onset_doy", "onset of rise (day of year)", "viridis", False)], start=1):
                v = s2[col].to_numpy(float)
                lim = np.nanpercentile(np.abs(v), 95) if sym else None
                sc = ax[r, c_i].scatter(s2.cx, s2.cy, c=v, s=520, marker="s", cmap=cmap,
                                        vmin=-lim if sym else None, vmax=lim if sym else None)
                ax[r, c_i].set_xlim(0, 409); ax[r, c_i].set_ylim(217, 0); ax[r, c_i].set_aspect("equal")
                ax[r, c_i].set_title(f"camera {cam}: {ttl}"); plt.colorbar(sc, ax=ax[r, c_i], shrink=.8)
        fig.suptitle(f"{k} - shared curve (left) and where in the scene the rise differs (middle, right)", fontsize=12)
        fig.tight_layout()
        fig.savefig(Path(a.figdir) / f"phenology_{k}.png", dpi=110)
        plt.close(fig)
    print(f"figures -> {a.figdir}")


# --------------------------------------------------------------------------- #
# treatment vs control at ARRAY level (avoid pseudo-replication)
# --------------------------------------------------------------------------- #

def cmd_compare(a):
    from scipy import stats
    df = pd.read_csv(a.indices, parse_dates=["timestamp"], dtype={"camera": str})
    df["day"] = df["timestamp"].dt.floor("D")
    arr = df.groupby(["array_id", "treatment", "day"], as_index=False)[a.index].mean()
    per_array = arr.groupby(["array_id", "treatment"], as_index=False)[a.index].mean()
    t = per_array[per_array.treatment == a.treat_label][a.index].to_numpy()
    c = per_array[per_array.treatment == a.control_label][a.index].to_numpy()
    print(per_array.to_string(index=False))
    if len(t) < 2 or len(c) < 2:
        print("Need >=2 arrays per group for a test.")
        return
    tt = stats.ttest_ind(t, c, equal_var=False)
    sp = np.sqrt((t.var(ddof=1) + c.var(ddof=1)) / 2)
    d = (t.mean() - c.mean()) / sp if sp > 0 else np.nan
    print(f"\n{a.index}: treat mean={t.mean():.4f} control mean={c.mean():.4f} "
          f"diff={t.mean() - c.mean():.4f} Welch t p={tt.pvalue:.3f} Cohen d={d:.2f} (n={len(t)} vs {len(c)})")
    print("Association only - 3 vs 3 arrays gives very low power; prefer mixed models on trajectories.")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# dense (frame-level) stage, LSTM and dashboard: thin wrappers so the whole project runs from this one file
# --------------------------------------------------------------------------- #

TRUSTED = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5", "NIRv", "kNDVI"]
INDEX_META = {"camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "brightness"}


def _py(script: str, *args):
    import subprocess
    path = Path(__file__).resolve().parent / script
    if not path.exists():
        sys.exit(f"{script} not found next to canopy_pipeline.py")
    rc = subprocess.call([sys.executable, str(path), *[str(x) for x in args]])
    if rc:
        sys.exit(f"{script} failed (exit code {rc})")


def cmd_deep(a):
    """Dense stage: frame-level sun-angle correction + daywise detail table (intraday_ts.py), then the dynamic-factor model on
    the raw daily table and on the adjusted table (advanced_ts.py)."""
    out = Path(a.outdir)
    _py("intraday_ts.py", "--outdir", out, "--lat", a.lat, "--lon", a.lon, "--indices-list", *TRUSTED)
    for tag, f in (("raw", "indices_daily.csv"), ("adj", "indices_daily_adj.csv")):
        _py("advanced_ts.py", "run", out / f, "--indices-list", *TRUSTED, "--outdir", out, "--tag", tag, *(["--no-plot"] if tag == "raw" else []))


def cmd_lstm_all(a):
    """LSTM for every index column (uses the adjusted daywise table + within-day spread where available), then merge results."""
    import argparse as _ap
    out = Path(a.outdir)
    names = [c for c in pd.read_csv(out / "indices_daily.csv", nrows=0).columns if c not in INDEX_META]
    print(f"{len(names)} indices", flush=True)
    for k in names:
        try:
            _py("ts_models.py", "lstm", "--index", k, "--device", a.device, "--seeds", a.seeds, "--outdir", out, *(["--no-plot"] if k not in ("NDRE", "WI_WBI") else []))
        except SystemExit as e:
            print(f"  skipped {k}: {e}")
    cmd_merge_csv(_ap.Namespace(pattern=str(out / "lstm_results_*.csv"), out=str(out / "lstm_all_results.csv")))


def cmd_dashboard(a):
    _py("build_dashboard.py", a.outdir)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("inventory"); s.add_argument("roots", nargs="*", default=DEFAULT_ROOTS, help="default: both Dataset folders on this PC"); s.add_argument("--out", default="inventory.csv")
    s.add_argument("--workers", type=int, default=4)
    s.add_argument("--all-files", action="store_true", help="also QC cube files whose raw twin exists")
    s.add_argument("--resume", action="store_true"); s.add_argument("--chunk", type=int, default=2000)
    s.add_argument("--dark-frac", type=float, default=0.5, help="dark if brightness < frac * camera median")
    s.add_argument("--sat-frac", type=float, default=0.10, help="flag frames with > this fraction of clipped pixels")
    s.add_argument("--min-median", type=float, default=150, help="dark if median < this DN (of 1023)")
    s.add_argument("--min-spread", type=float, default=MIN_PATTERN_SPREAD,
                   help="8-bit frames whose 25-position pattern spread is below this are not mosaics")
    s.set_defaults(fn=cmd_inventory)

    s = sub.add_parser("verify-cubes"); s.add_argument("roots", nargs="*", default=DEFAULT_ROOTS); s.add_argument("--n", type=int, default=50)
    s.add_argument("--seed", type=int, default=0); s.add_argument("--out", default="verify_cubes.csv")
    s.set_defaults(fn=cmd_verify_cubes)

    s = sub.add_parser("check-8bit"); s.add_argument("inventory"); s.add_argument("--out", default="check_8bit.csv")
    s.add_argument("--ref-month", type=int, default=4, help="month (1-12) to take real mosaic reference frames from")
    s.add_argument("--max-hours", type=float, default=1.5, help="use frames within this many hours of 12:00 UTC")
    s.add_argument("--per-group", type=int, default=1, help="test frames per (extension, month)")
    s.set_defaults(fn=cmd_check_8bit)

    s = sub.add_parser("daily-summary"); s.add_argument("inventory"); s.add_argument("--out", default="daily_summary.csv")
    s.add_argument("--frames-out", default="analysis_frames.csv")
    s.add_argument("--hours", type=float, nargs=2, default=[10, 14], help="UTC window, e.g. 10 14")
    s.add_argument("--every", type=int, default=1, help="keep every n-th frame inside the window")
    s.set_defaults(fn=cmd_daily_summary)

    s = sub.add_parser("quicklook"); s.add_argument("inventory"); s.add_argument("--outdir", default="quicklooks")
    s.add_argument("--months", type=int, nargs="+", default=[1, 2, 3, 4, 5, 6])
    s.add_argument("--max-hours", type=float, default=1.5)
    s.set_defaults(fn=cmd_quicklook)

    s = sub.add_parser("track-shift"); s.add_argument("inventory"); s.add_argument("--out", default="camera_shift.csv")
    s.add_argument("--ref-date", default="2026-04-15", help="reference day (also use it for draw-rois)")
    s.add_argument("--max-hours", type=float, default=1.5); s.add_argument("--workers", type=int, default=4)
    s.add_argument("--every-days", type=int, default=1); s.add_argument("--min-response", type=float, default=0.3)
    s.add_argument("--warn-px", type=float, default=2.0)
    s.set_defaults(fn=cmd_track_shift)

    s = sub.add_parser("draw-rois"); s.add_argument("--inventory"); s.add_argument("--camera")
    s.add_argument("--frame", help="explicit image path instead of picking from the inventory")
    s.add_argument("--ref-date", default="2026-04-15"); s.add_argument("--out", required=True, help="e.g. labels_245.npy")
    s.add_argument("--load", help="existing *_polys.json to continue editing"); s.add_argument("--scale", type=int, default=3)
    s.set_defaults(fn=cmd_draw_rois)

    s = sub.add_parser("auto-rois"); s.add_argument("inventory"); s.add_argument("--camera", required=True)
    s.add_argument("--out", required=True, help="e.g. labels_245.npy"); s.add_argument("--ref-date", default="2026-04-15")
    s.add_argument("--days", type=int, default=4, help="use frames within +/- this many days of the reference day")
    s.add_argument("--n-frames", type=int, default=9); s.add_argument("--max-hours", type=float, default=1.5)
    s.add_argument("--tile", type=int, default=24, help="tile size in cube pixels (24 = ~120 raw px)")
    s.add_argument("--min-valid", type=float, default=0.65, help="fraction of a tile that must be clean canopy")
    s.add_argument("--margin", type=int, default=6, help="border margin in px (camera shifts)")
    s.set_defaults(fn=cmd_auto_rois)

    s = sub.add_parser("overlay-rois"); s.add_argument("inventory"); s.add_argument("labels"); s.add_argument("--camera", required=True)
    s.add_argument("--months", type=int, nargs="+", default=[1, 2, 3, 4, 5, 6]); s.add_argument("--shift-table")
    s.add_argument("--outdir", default="roi_overlays")
    s.set_defaults(fn=cmd_overlay_rois)

    s = sub.add_parser("tile-qc"); s.add_argument("spectra"); s.add_argument("--qc-out", default="tile_qc.csv")
    s.add_argument("--daily-out", default="spectra_daily.csv")
    s.add_argument("--min-cover", type=float, default=0.90); s.add_argument("--min-ret", type=float, default=0.80)
    s.set_defaults(fn=cmd_tile_qc)

    s = sub.add_parser("rebase-paths"); s.add_argument("csvs", nargs="+")
    s.add_argument("--data-dir", default=DATA_DIR, help="folder that contains 'Dataset 245' and 'Dataset 246' on THIS pc")
    s.set_defaults(fn=cmd_rebase_paths)

    s = sub.add_parser("label-info"); s.add_argument("labels"); s.set_defaults(fn=cmd_label_info)

    s = sub.add_parser("merge-csv"); s.add_argument("pattern", help='e.g. "D:\\# Mohid-FYP\\canopy\\spectra_245_*.csv"')
    s.add_argument("--out", required=True); s.set_defaults(fn=cmd_merge_csv)

    s = sub.add_parser("make-band-map"); s.add_argument("--out", default="band_map.json"); s.set_defaults(fn=cmd_make_band_map)

    s = sub.add_parser("cube"); s.add_argument("image", help="any raw/cube/legacy TIFF"); s.add_argument("--out", default="cube.npy")
    s.add_argument("--register", action="store_true"); s.add_argument("--ref-band", type=int, default=12)
    s.add_argument("--dark"); s.add_argument("--white"); s.add_argument("--white-reflectance", type=float, default=0.99)
    s.set_defaults(fn=cmd_cube)

    s = sub.add_parser("roi-spectra"); s.add_argument("inventory"); s.add_argument("labels")
    s.add_argument("--roi-table"); s.add_argument("--out", default="spectra.csv")
    s.add_argument("--min-pixels", type=int, default=50); s.add_argument("--register", action="store_true")
    s.add_argument("--camera", help="camera ID, e.g. 245"); s.add_argument("--month", help="e.g. 2026-04")
    s.add_argument("--workers", type=int, default=4); s.add_argument("--chunk", type=int, default=500)
    s.add_argument("--resume", action="store_true")
    s.add_argument("--shift-table", help="track-shift CSV: moves the ROI masks with the camera, day by day")
    s.set_defaults(fn=cmd_roi_spectra)

    s = sub.add_parser("indices"); s.add_argument("spectra", help="spectra_all.csv or spectra_daily.csv"); s.add_argument("band_map")
    s.add_argument("--out", default="indices.csv")
    s.add_argument("--relative-ref", nargs=2, metavar=("START", "END"), help="reference window, e.g. 2026-03-15 2026-04-15")
    s.add_argument("--ref-reflectance", type=float, default=0.3, help="flat reflectance assumed for the reference period")
    s.set_defaults(fn=cmd_indices)

    s = sub.add_parser("phenology"); s.add_argument("indices", help="indices_daily.csv")
    s.add_argument("--indices-list", nargs="+", default=["WI_WBI", "NDRE", "NDVI", "CIre"])
    s.add_argument("--out", default="tile_phenology.csv"); s.add_argument("--figdir", default="phenology_figures")
    s.add_argument("--smooth", type=int, default=7); s.add_argument("--start", default="2026-03-15")
    s.add_argument("--ref-end", default="2026-04-15"); s.add_argument("--late-start", default="2026-05-01")
    s.add_argument("--onset-from", default="2026-04-10"); s.add_argument("--onset-to", default="2026-05-31")
    s.set_defaults(fn=cmd_phenology)

    s = sub.add_parser("deep"); s.add_argument("--outdir", default=PROJECT_DIR)
    s.add_argument("--lat", type=float, default=52.80); s.add_argument("--lon", type=float, default=-2.30); s.set_defaults(fn=cmd_deep)
    s = sub.add_parser("lstm-all"); s.add_argument("--outdir", default=PROJECT_DIR); s.add_argument("--device", default="auto")
    s.add_argument("--seeds", type=int, default=3); s.set_defaults(fn=cmd_lstm_all)
    s = sub.add_parser("dashboard"); s.add_argument("--outdir", default=PROJECT_DIR); s.set_defaults(fn=cmd_dashboard)

    s = sub.add_parser("compare"); s.add_argument("indices"); s.add_argument("--index", default="NDRE")
    s.add_argument("--treat-label", default="eCO2"); s.add_argument("--control-label", default="ambient")
    s.set_defaults(fn=cmd_compare)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
