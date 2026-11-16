#!/usr/bin/env python3
"""Build the dashboard's static data files from the CanopyPulse pipeline outputs.

    python tools/prepare_data.py --analysis <folder with the pipeline outputs> [options]

Inputs (everything is read, nothing is modified):
  --analysis     folder produced by canopy_go.ps1 (indices_daily.csv, spectra_daily.csv, inventory_v2.csv, ...)
  --prev-lstm    optional zip/folder holding the FIRST LSTM run (daily means) -> lstm_all_results.csv
  --ablation     optional zip/folder with the no-spread ablation run -> lstm_results_*.csv
  --frames-from  optional dataset folder (the one holding "Dataset 245" and "Dataset 246"): example frames for the spectral
                 viewer and the tile-map background pictures are read from it
  --docs         optional folder with the reference documents (.docx/.pdf) for the literature and catalogue pages
  --out          output folder (default: public/data)

Every output is a plain JSON (or little-endian uint16 .bin for sample cubes) and carries a provenance label:
  "result"     computed by the pipeline from the full 2026 dataset
  "sample"     single example frames from the dataset, shown as recorded (spectral viewer only)
  "reference"  transcribed from the project's documents / literature
Re-run this script after each pipeline run; the dashboard picks up whatever files exist (see public/data/manifest.json).
"""
from __future__ import annotations

import argparse
import io
import json
import math
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

TRUSTED = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5", "NIRv", "kNDVI"]
UNRELIABLE = ["MTCI", "Maccioni", "IRECI", "S2REP", "REP_LE", "REP_extrap", "REDSI", "MRESRI", "TTVI"]
META_COLS = {"camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy",
             "brightness", "elev_mean"}
BRANCHES = {
    "chlorophyll": ["CIre", "MTCI", "NDRE", "IRECI", "S2REP", "REP_LE", "REP_extrap", "Maccioni", "SR705", "ND705", "VOG1",
                    "VOG2", "NDI_704_665", "REAI", "Rededge_dr"],
    "photosynthesis": ["NIRv", "kNDVI", "EVI2", "MTCI", "CIre", "NDRE", "FCVI", "SCCCI", "VOG2", "R755", "R936", "RVI_SR", "RDVI"],
    "structure": ["IRECI", "NIRv", "kNDVI", "EVI2", "S2REP", "TTVI", "NAOC", "ISI", "NDVI"],
    "stress": ["RVSI", "REDSI", "MRESRI", "Rededge_dr", "REP_LE", "WI_WBI", "Ctr2", "Ctr4", "Ctr5", "NDI45", "NDRE", "CIre",
               "Maccioni", "TTVI"],
}
BRANCH_LABEL = {"chlorophyll": "Chlorophyll & nitrogen", "photosynthesis": "Photosynthesis & GPP",
                "structure": "Canopy structure & biomass", "stress": "Stress responses"}


# ---------------------------------------------------------------------------------------------------------------- utils
def sig(x, n=4):
    """Round to n significant digits; NaN/inf -> None."""
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return x
    if not math.isfinite(x):
        return None
    if x == 0:
        return 0
    return float(f"{x:.{n}g}")


def arr(a, n=4):
    return [sig(v, n) for v in np.asarray(a, dtype=float).ravel()]


PLAIN = [(" \u2014 ", ", "), ("\u2014", "-"), ("\u2013", "-"), ("\u2212", "-"), ("\u201c", "'"), ("\u201d", "'"),
         ("\u2018", "'"), ("\u2019", "'"), ("\u2026", "..."), (" \u2192 ", " to "), ("\u2192", "to"), ("\u00d7", "x"),
         ("\u00f7", "/"), ("\u2248 ", "about "), ("\u2248", "about "), (" \u00b7 ", ", ")]


def plain(o):
    """Plain punctuation in every text the dashboard shows (dashes, curly quotes, arrows, multiplication signs)."""
    if isinstance(o, str):
        for k, v in PLAIN:
            o = o.replace(k, v)
        return o
    if isinstance(o, list):
        return [plain(x) for x in o]
    if isinstance(o, dict):
        return {k: plain(v) for k, v in o.items()}
    return o


def write(out: Path, name: str, obj, provenance: str, source: str, note: str = ""):
    source = re.sub(r"\b[0-9a-f]{8}-(?=\w)", "", source)          # drop upload-id prefixes from file names
    obj, note = plain(obj), plain(note)
    payload = {"provenance": provenance, "source": source, "note": note,
               "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "data": obj}
    p = out / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    MANIFEST[name] = {"provenance": provenance, "source": source, "bytes": p.stat().st_size}
    print(f"  {name:42s} {p.stat().st_size / 1024:8.1f} KB  [{provenance}]")


MANIFEST: dict = {}


def read_csv_any(src, member: str, **kw):
    """Read `member` from a folder or a zip (searching nested paths)."""
    src = Path(src)
    if src.is_dir():
        hits = list(src.rglob(member))
        return pd.read_csv(hits[0], **kw) if hits else None
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if n.endswith(member)]
        return pd.read_csv(io.BytesIO(z.read(names[0])), **kw) if names else None


def concat_any(src, pattern: str):
    src = Path(src)
    rx = re.compile(pattern)
    frames = []
    if src.is_dir():
        for p in src.rglob("*.csv"):
            if rx.search(p.name):
                frames.append(pd.read_csv(p, dtype={"camera": str}))
    else:
        with zipfile.ZipFile(src) as z:
            for n in z.namelist():
                if rx.search(Path(n).name):
                    frames.append(pd.read_csv(io.BytesIO(z.read(n)), dtype={"camera": str}))
    return pd.concat(frames, ignore_index=True) if frames else None


# --------------------------------------------------------------------------------------------------------- data blocks
def block_inventory(a, out):
    inv = pd.read_csv(a / "inventory_v2.csv", dtype={"camera": str, "error": str}, parse_dates=["timestamp"], low_memory=False)
    ok = inv[inv["ok"] == True].copy()
    ok["month"] = ok["timestamp"].dt.strftime("%Y-%m")
    for c in ("flag_dark", "flag_saturation", "flag_not_mosaic", "flag_ok_for_analysis"):
        ok[c] = ok[c].fillna(False).astype(bool)
    g = ok.groupby(["camera", "month", "image_type"]).agg(
        frames=("file", "size"), dark=("flag_dark", "sum"), saturated=("flag_saturation", "sum"),
        not_mosaic=("flag_not_mosaic", "sum"), usable=("flag_ok_for_analysis", "sum")).reset_index()
    monthly = [{k: (int(v) if isinstance(v, (np.integer,)) else v) for k, v in r.items()} for r in g.to_dict("records")]
    days = ok.groupby("camera")["timestamp"].apply(lambda s: s.dt.normalize().nunique()).to_dict()
    span = (inv["timestamp"].min(), inv["timestamp"].max())
    all_days = pd.date_range(span[0].normalize(), span[1].normalize())
    have = set(ok["timestamp"].dt.normalize())
    missing = [d.strftime("%Y-%m-%d") for d in all_days if d not in have]
    bad = inv[inv["ok"] != True]
    ts = ok[["camera", "timestamp"]].drop_duplicates().sort_values(["camera", "timestamp"])
    ts["gap"] = ts.groupby("camera")["timestamp"].diff().dt.total_seconds() / 60
    ts["month"] = ts["timestamp"].dt.strftime("%Y-%m")
    cadence = ts.groupby(["camera", "month"])["gap"].median().round(2).reset_index().to_dict("records")
    summary = {
        "files_total": int(len(inv)), "files_ok": int(len(ok)), "files_unreadable": int(len(bad)),
        "unreadable": [{"file": Path(str(f).replace("\\", "/")).name, "error": str(e)} for f, e in zip(bad["file"], bad["error"])],
        "by_type": {k: int(v) for k, v in ok["image_type"].value_counts().items()},
        "usable_by_camera": {k: int(v) for k, v in ok.groupby("camera")["flag_ok_for_analysis"].sum().items()},
        "usable_total": int(ok["flag_ok_for_analysis"].sum()),
        "days_with_data": {k: int(v) for k, v in days.items()}, "calendar_days": len(all_days),
        "missing_days": missing, "first": span[0].strftime("%Y-%m-%d %H:%M"), "last": span[1].strftime("%Y-%m-%d %H:%M"),
        "cadence_min": cadence,
    }
    write(out, "inventory.json", {"monthly": monthly, "summary": summary}, "result", "inventory_v2.csv",
          "One row per image file after content-based classification and QC flags.")
    return summary


def block_daily(a, out):
    d = pd.read_csv(a / "daily_summary.csv", dtype={"camera": str})
    keep = ["camera", "day", "frames", "usable", "window_usable", "first_light_h", "last_light_h", "daylight_h",
            "win_brightness", "win_frac_saturated", "max_gap_min", "sources"]
    d = d[keep]
    recs = []
    for r in d.to_dict("records"):
        recs.append({k: (sig(v) if isinstance(v, float) else v) for k, v in r.items()})
    write(out, "daily.json", recs, "result", "daily_summary.csv", "One row per camera and day.")
    af = pd.read_csv(a / "analysis_frames.csv", dtype={"camera": str}, parse_dates=["timestamp"], usecols=["camera", "timestamp"])
    af["hour"] = af["timestamp"].dt.hour + af["timestamp"].dt.minute / 60
    return int(len(af))


def block_shift(a, out):
    s = pd.read_csv(a / "camera_shift.csv", dtype={"camera": str})
    recs = [{"camera": r.camera, "day": r.day, "dx": sig(r.dx, 3), "dy": sig(r.dy, 3), "response": sig(r.response, 3),
             "reliable": bool(r.reliable), "source": r.source} for r in s.itertuples()]
    write(out, "camera_shift.json", recs, "result", "camera_shift.csv",
          "Daily image shift (cube pixels) of a midday frame vs the 15 April reference frame; response = phase-correlation confidence.")


def block_qc_checks(a, out):
    c8 = pd.read_csv(a / "check_8bit.csv", dtype={"camera": str})
    c8 = [{k: (sig(v) if isinstance(v, float) else v) for k, v in r.items() if k != "file"} for r in c8.to_dict("records")]
    vc = pd.read_csv(a / "verify_cubes.csv")
    write(out, "qc_checks.json", {"check_8bit": c8, "verify_cubes": {"pairs": int(len(vc)), "identical": int(vc["identical"].sum())}},
          "result", "check_8bit.csv, verify_cubes.csv")


def block_tiles(a, out):
    qc = pd.read_csv(a / "tile_qc.csv", dtype={"camera": str})
    tiles = {}
    for cam, g in qc.groupby("camera"):
        roi = pd.read_csv(a / f"roi_{cam}.csv")
        m = g.merge(roi[["roi_id", "tile_row", "tile_col", "valid_frac", "n_pixels_ref"]], on="roi_id", how="left")
        tiles[cam] = [{"id": int(r.roi_id), "cx": int(r.cx), "cy": int(r.cy), "row": int(r.tile_row), "col": int(r.tile_col),
                       "good": bool(r.good), "coverage": sig(r.coverage, 3), "retention": sig(r.retention, 3),
                       "reason": (r.reason if isinstance(r.reason, str) else ""), "pixels": int(r.n_pixels_ref)} for r in m.itertuples()]
    write(out, "tiles.json", {"grid": {"width": 409, "height": 217, "tile": 24}, "tiles": tiles}, "result", "tile_qc.csv, roi_<camera>.csv",
          "Automatic 24x24-pixel canopy tiles; good = kept by tile QC. array_id / treatment are still unlabelled.")


def smooth_matrix(P: pd.DataFrame, w=7):
    return P.rolling(w, min_periods=3, center=True).median()


def block_indices(a, out, catalog_names):
    raw = pd.read_csv(a / "indices_daily.csv", dtype={"camera": str}, parse_dates=["day"])
    adjp = a / "indices_daily_adj.csv"
    adj = pd.read_csv(adjp, dtype={"camera": str}, parse_dates=["day"]) if adjp.exists() else None
    names = [c for c in raw.columns if c not in META_COLS]
    days = pd.date_range(raw["day"].min(), raw["day"].max())
    daystr = [d.strftime("%Y-%m-%d") for d in days]
    index_list = []
    for k in names:
        obj = {"name": k, "days": daystr, "cameras": {}}
        for cam, g in raw.groupby("camera"):
            P = g.pivot(index="day", columns="roi_id", values=k).reindex(days)
            c = {"median": arr(P.median(axis=1)), "q25": arr(P.quantile(.25, axis=1)), "q75": arr(P.quantile(.75, axis=1)),
                 "tile_ids": [int(t) for t in P.columns], "tiles": [arr(v, 3) for v in smooth_matrix(P).T.to_numpy()]}
            if adj is not None and k in adj.columns:
                A = adj[adj.camera == cam].pivot(index="day", columns="roi_id", values=k).reindex(days)
                c["adj"] = {"median": arr(A.median(axis=1)), "q25": arr(A.quantile(.25, axis=1)), "q75": arr(A.quantile(.75, axis=1)),
                            "tile_ids": [int(t) for t in A.columns], "tiles": [arr(v, 3) for v in smooth_matrix(A).T.to_numpy()]}
                if f"{k}_sd" in adj.columns:
                    S = adj[adj.camera == cam].pivot(index="day", columns="roi_id", values=f"{k}_sd").reindex(days)
                    c["adj"]["within_day_sd"] = arr(S.median(axis=1))
            obj["cameras"][cam] = c
        write(out, f"indices/{k}.json", obj, "result", "indices_daily.csv" + (", indices_daily_adj.csv" if adj is not None and k in adj.columns else ""),
              "Relative to 15 Mar-15 Apr (no calibration frames yet): read trends, not absolute values. Tiles = 7-day rolling median.")
        index_list.append({"name": k, "adjusted": bool(adj is not None and k in adj.columns)})
    return index_list, len(raw)


def block_spectra(a, out):
    sp = pd.read_csv(a / "spectra_daily.csv", dtype={"camera": str}, parse_dates=["day"])
    sh = [f"shape_b{i:02d}" for i in range(25)]
    wl = json.loads((a / "band_map.json").read_text())["wavelengths_nm"]
    days = pd.date_range(sp["day"].min(), sp["day"].max())
    res = {"wavelengths": wl, "days": [d.strftime("%Y-%m-%d") for d in days], "cameras": {}}
    for cam, g in sp.groupby("camera"):
        G = g.groupby("day")[sh].median().reindex(days)
        ref = G["2026-03-15":"2026-04-15"].median()
        rel = (G / ref - 1) * 100
        rel = rel.rolling(7, min_periods=3, center=True).median()
        g2 = g.copy(); g2["month"] = g2["day"].dt.strftime("%Y-%m")
        monthly = g2.groupby("month")[sh].median()
        res["cameras"][cam] = {"waterfall_pct": [arr(rel[b], 3) for b in sh],
                               "monthly_shape": {m: arr(v, 4) for m, v in monthly.iterrows()},
                               "brightness": arr(g.groupby("day")["brightness"].median().reindex(days), 4)}
    write(out, "spectra.json", res, "result", "spectra_daily.csv",
          "Spectral shape = band / mean of the 25 bands (removes overall brightness and auto-exposure). Waterfall: % change vs 15 Mar-15 Apr, 7-day median.")


def block_phenology(a, out):
    res = {}
    cc = a / "tile_phenology_camera_curve.csv"
    if cc.exists():
        res["camera_curve"] = pd.read_csv(cc, dtype={"camera": str}).round(5).to_dict("records")
    tp = a / "tile_phenology.csv"
    if tp.exists():
        t = pd.read_csv(tp, dtype={"camera": str})
        t = t.dropna(subset=["onset_doy"])
        res["tiles"] = [{"index": r.index, "camera": r.camera, "id": int(r.roi_id), "onset_doy": int(r.onset_doy),
                         "slope_z": sig(r.slope_anomaly_z, 3), "amplitude": sig(r.amplitude, 3)} for r in t.itertuples()]
    gps = sorted(a.glob("gp_onset_*.csv"))
    if gps:
        g = pd.concat([pd.read_csv(f, dtype={"camera": str}) for f in gps], ignore_index=True)
        g = g.dropna(subset=["onset_median"])
        res["gp_adj"] = g.astype({"onset_median": str, "onset_5pct": str, "onset_95pct": str}).to_dict("records")
    for tag in ("raw", "adj"):
        f = a / f"factor_summary_{tag}.csv"
        if f.exists():
            s = pd.read_csv(f, dtype={"camera": str})
            res[f"factor_{tag}"] = [{k: (sig(v) if isinstance(v, float) else v) for k, v in r.items()} for r in s.to_dict("records")]
        z = a / f"tile_factor_zones_{tag}.csv"
        if z.exists():
            s = pd.read_csv(z, dtype={"camera": str})
            res[f"zones_{tag}"] = [{"index": r.index, "camera": r.camera, "id": int(r.roi_id), "loading": sig(r.loading, 3),
                                    "resid_z": sig(r.resid_slope_z, 3), "zone": int(r.zone)} for r in s.itertuples()]
    write(out, "phenology.json", res, "result", "tile_phenology*.csv, gp_onset_*.csv, factor_summary_*.csv, tile_factor_zones_*.csv",
          "All index columns. Gaussian-process onsets: 0/400 draws crossing the threshold means no onset. Rows a method could not fit are absent.")


def block_factor_curves(a, out):
    """Recompute the shared-factor Kalman curves with the pipeline's own advanced_ts.analyse (no new method)."""
    try:
        import advanced_ts as at
    except Exception as e:  # pragma: no cover
        print("  advanced_ts not importable, factor curves skipped:", e); return
    import argparse as ap
    opts = ap.Namespace(ref_start="2026-03-15", ref_end="2026-04-15", onset_from="2026-04-01", late_start="2026-05-01")
    res = {}
    for tag, f in (("raw", "indices_daily.csv"), ("adj", "indices_daily_adj.csv")):
        p = a / f
        if not p.exists():
            continue
        d = pd.read_csv(p, dtype={"camera": str}, parse_dates=["day"])
        fs = a / f"factor_summary_{tag}.csv"
        keys = list(pd.read_csv(fs)["index"].unique()) if fs.exists() else TRUSTED
        for k in keys:
            if k not in d.columns:
                continue
            for cam in ("245", "246"):
                try:
                    summ, tiles, ts = at.analyse(d, k, cam, opts)
                except Exception as e:  # an index whose series cannot be modelled is skipped, not fatal
                    print(f"    factor {k} {cam} {tag} skipped: {e}"); continue
                days, f_, level, lse, slope, sse, onset = ts
                res.setdefault(k, {}).setdefault(tag, {})[cam] = {
                    "days": [x.strftime("%Y-%m-%d") for x in days], "factor": arr(f_), "level": arr(level), "level_se": arr(lse),
                    "slope": arr(slope), "slope_se": arr(sse), "onset": (onset.strftime("%Y-%m-%d") if pd.notna(onset) else None),
                    "moran_I": sig(summ["moran_I"], 3), "moran_p": sig(summ["moran_p"], 3)}
        print(f"    factor curves ({tag}) done")
    write(out, "factor_curves.json", res, "result", "advanced_ts.analyse on indices_daily(_adj).csv",
          "Shared scene factor: local-linear-trend + AR(1) weather, Kalman-smoothed, 95% bands = level +/- 1.96 se.")


def block_elevation(a, out):
    s = a / "elevation_summary.csv"
    if not s.exists():
        return
    summ = pd.read_csv(s, dtype={"camera": str}).round(4).to_dict("records")
    r = pd.read_csv(a / "elevation_response.csv", dtype={"camera": str})
    curves = {}
    for (cam, k), g in r.groupby(["camera", "index"]):
        curves.setdefault(k, {})[cam] = {"elev": arr(g.elev, 4), "h": arr(g.h, 4), "slope": arr(g.slope_per_deg, 4)}
    write(out, "elevation.json", {"summary": summ, "curves": curves}, "result", "elevation_summary.csv, elevation_response.csv",
          "Within-day response of each index to solar elevation, measured from about 575,000 tile-frames (10:00-14:00 UTC).")


def lstm_skill(df):
    p = df.pivot_table(index=["index", "camera", "cut", "h"], columns="model", values="rmse").reset_index()
    p["lstm"] = 1 - p["lstm"] / p["persistence"]
    p["ridge"] = 1 - p["ridge_ar"] / p["persistence"]
    return p[["index", "camera", "cut", "h", "lstm", "ridge"]]


def block_models(a, out, prev_lstm, ablation, eval_dirs=None, dense_lstm=None, dense_note=None):
    runs = []
    if prev_lstm:
        df = read_csv_any(prev_lstm, "lstm_all_results.csv", dtype={"camera": str})
        if df is None:
            df = concat_any(prev_lstm, r"^lstm_results_.*\.csv$")
        if df is not None:
            runs.append(("daily", "Daily means", "Daily median tile values; inputs: own series + camera curve", df))
    dense = None
    if dense_lstm:                                    # a newer dense run (folder/zip of lstm_results_*.csv)
        dense = concat_any(dense_lstm, r"^lstm_results_.*\.csv$")
    elif (a / "lstm_all_results.csv").exists():
        dense = pd.read_csv(a / "lstm_all_results.csv", dtype={"camera": str})
    if dense is not None:
        runs.append(("dense", "Dense inputs", dense_note or
                     "Sun-angle-adjusted values + within-day spread for the 14 indices adjusted at the time; plain daily values for the others", dense))
    if ablation:
        df = concat_any(ablation, r"^lstm_results_.*\.csv$")
        if df is not None:
            if "index" not in df.columns:
                df["index"] = "?"
            runs.append(("nospread", "Dense, no spread (ablation)", f"Sun-angle-adjusted values without the spread channel ({df['index'].nunique()} indices)", df))
    res = {"runs": [], "rows": []}
    for key, label, desc, df in runs:
        sk = lstm_skill(df)
        res["runs"].append({"key": key, "label": label, "description": desc, "indices": int(sk["index"].nunique()), "cases": int(len(sk)),
                            "median_lstm": sig(sk.lstm.median(), 3), "median_ridge": sig(sk.ridge.median(), 3),
                            "lstm_beats_persistence": sig((sk.lstm > 0).mean(), 3), "lstm_beats_ridge": sig((sk.lstm > sk.ridge).mean(), 3)})
        for r in sk.itertuples():
            res["rows"].append([key, r.index, r.camera, r.cut, int(r.h), sig(r.lstm, 3), sig(r.ridge, 3)])
    res["row_fields"] = ["run", "index", "camera", "cut", "h", "lstm_skill", "ridge_skill"]
    ev, ev_lstm = {}, {}
    for d in [a, *(eval_dirs or [])]:
        for f in sorted(Path(d).glob("forecast_eval_*.csv")):
            k = f.stem.replace("forecast_eval_", "")
            t = pd.read_csv(f, dtype={"camera": str}).round(4)
            (ev_lstm if "lstm" in set(t.model) else ev)[k] = t.to_dict("records")
    res["rolling_eval"] = ev            # classical models, every forecast origin
    res["rolling_eval_lstm"] = ev_lstm  # runs that include the LSTM (scored on every 7th origin only)
    write(out, "models.json", res, "result", "lstm_all_results.csv (runs), lstm_results_*.csv (ablation), forecast_eval_*.csv",
          "Skill = 1 - RMSE(model) / RMSE(persistence); > 0 beats 'tomorrow = today'. Four forecast start dates, 3 seeds, horizons 1/7/14 days.")


# Example frames: four single raw frames from the dataset (two per camera, an 8-bit winter frame and a 10-bit spring frame)
# for the spectral explorer, and one frame per camera as the background picture of the tile maps.
# spectral-explorer frames: one frame every two weeks per camera, 24 Jan to 30 May, all close to 12:00 UTC,
# so the index images form an even time series from winter to full leaf
EXAMPLE_FRAMES = [
    ("245", "45-image_20260124_120612.tiff"),
    ("245", "45-image_20260207_120257.tiff"),
    ("245", "45-image_20260221_120704.tiff"),
    ("245", "45-image_20260307_120409.tiff"),
    ("245", "45-image_20260321_120716_raw.tiff"),
    ("245", "45-image_20260404_120223_raw.tiff"),
    ("245", "45-image_20260418_120603_raw.tiff"),
    ("245", "45-image_20260502_120213_raw.tiff"),
    ("245", "45-image_20260516_120117_raw.tiff"),
    ("245", "45-image_20260530_120740_raw.tiff"),
    ("246", "46-image_20260124_120601.tiff"),
    ("246", "46-image_20260207_120247.tiff"),
    ("246", "46-image_20260221_120653.tiff"),
    ("246", "46-image_20260307_120358.tiff"),
    ("246", "46-image_20260321_120705_raw.tiff"),
    ("246", "46-image_20260404_120211_raw.tiff"),
    ("246", "46-image_20260418_120550_raw.tiff"),
    ("246", "46-image_20260502_120203_raw.tiff"),
    ("246", "46-image_20260516_120105_raw.tiff"),
    ("246", "46-image_20260530_120728_raw.tiff"),
]
REF_WINDOW = ("2026-03-15", "2026-04-15")      # same reference window and flat reflectance as the index stage
REF_REFLECTANCE = 0.3
SCENE_FRAMES = {"245": "45-image_20260601_084245_raw.tiff", "246": "46-image_20260401_101450_raw.tiff"}


def find_frame(roots: list[Path], name: str, cam: str, a: Path) -> Path | None:
    """Locate a frame by file name under the dataset (Dataset <cam>/2026/<month>/<name>), or any folder given.
    If it is not there, use the usable analysis frame of the same camera closest to the same date and time."""
    month = f"{name.split('_')[1][4:6]}" if "_" in name else ""
    for r in roots:
        for c in (r / f"Dataset {cam}" / "2026" / month / name, r / name):
            if c.exists():
                return c
    for r in roots:
        hits = list(r.rglob(name)) if r.is_dir() else []
        if hits:
            return hits[0]
    fr = a / "analysis_frames.csv"
    if fr.exists():
        import canopy_pipeline as cp
        info = cp.parse_name(name)
        d = pd.read_csv(fr, dtype={"camera": str}, usecols=lambda c: c in ("file", "camera", "timestamp"), parse_dates=["timestamp"])
        d = d[d.camera == cam]
        if info and len(d):
            best = d.iloc[(d.timestamp - info["timestamp"]).abs().argsort().iloc[0]]
            p = Path(best.file)
            if p.exists():
                return p
    return None


def block_example_frames(a, out, roots: list[Path]):
    if not roots:
        print("  example frames skipped (no --frames-from)"); return {}
    import canopy_pipeline as cp
    from PIL import Image
    used = {}
    for cam, name in SCENE_FRAMES.items():                        # tile-map backgrounds
        p = find_frame(roots, name, cam, a)
        if not p:
            continue
        cube, info = cp.load_spectral(p)
        img = cube.astype(np.float32).mean(0)
        lo, hi = np.percentile(img, [1, 99])
        u8 = ((img - lo) / max(hi - lo, 1e-6) * 255).clip(0, 255).astype(np.uint8)
        (ROOT / "public" / "img").mkdir(parents=True, exist_ok=True)
        Image.fromarray(u8).save(ROOT / "public" / "img" / f"scene_{cam}.png", optimize=True)
        used[cam] = p.name
    frames = []
    (ROOT / "public" / "sample").mkdir(parents=True, exist_ok=True)
    for cam, name in EXAMPLE_FRAMES:                              # spectral-explorer frames
        p = find_frame(roots, name, cam, a)
        if not p:
            print("  example frame not found:", name); continue
        cube, info = cp.load_spectral(p)                       # (25, 217, 409) unshifted; mosaic8 already x4
        c = cube.astype(np.float32)
        H, W = c.shape[1] // 2 * 2, c.shape[2] // 2 * 2
        c = c[:, :H, :W].reshape(25, H // 2, 2, W // 2, 2).mean((2, 4))
        c = np.round(c).astype("<u2")
        stem = p.stem
        c.tofile(ROOT / "public" / "sample" / f"{stem}.bin")
        frames.append({"file": p.name, "bin": f"sample/{stem}.bin", "camera": cam, "source_type": info["image_type"],
                       "time": cp.parse_name(p.name)["timestamp"].strftime("%Y-%m-%d %H:%M"),
                       "bands": 25, "height": int(H // 2), "width": int(W // 2), "scale": "10-bit DN (8-bit frames x4)",
                       "max": int(c.max())})
    write(out, "sample_frames.json", frames, "sample", "single raw frames from the dataset",
          "Raw sensor counts from single frames, 2x2-averaged. Uncalibrated; band order = B00 (665 nm) .. B24 (975 nm).")
    return used


def block_image_ref(a, out):
    """What the browser needs to turn a raw frame into index images on the same scale as the index tables:
    the per-band reference counts of each camera (median over tiles and days in the reference window, exactly as
    the index stage uses them) and the 2nd to 98th percentile of every index over all good tiles and days."""
    sp = a / "spectra_daily.csv"
    if not sp.exists():
        print("  image_ref.json skipped (no spectra_daily.csv)"); return
    bands = [f"med_b{i:02d}" for i in range(25)]
    df = pd.read_csv(sp, usecols=["camera", "roi_id", "day"] + bands, dtype={"camera": str}, parse_dates=["day"])
    df = df[df["roi_id"] != -1]
    s0, s1 = (pd.Timestamp(x) for x in REF_WINDOW)
    ref = df[(df["day"] >= s0) & (df["day"] <= s1)].groupby("camera")[bands].median()
    ranges = {}
    ip = a / "indices_daily.csv"
    if ip.exists():
        ind = pd.read_csv(ip, dtype={"camera": str})
        ind = ind[ind["roi_id"] != -1] if "roi_id" in ind.columns else ind
        for c in [c for c in ind.columns if c not in META_COLS]:
            v = pd.to_numeric(ind[c], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
            if len(v):
                ranges[c] = [round(float(v.quantile(0.02)), 6), round(float(v.quantile(0.98)), 6)]
    write(out, "image_ref.json", {"window": list(REF_WINDOW), "ref_reflectance": REF_REFLECTANCE,
                                  "ref_counts": {cam: [round(float(x), 3) for x in row] for cam, row in ref.iterrows()},
                                  "season_range": ranges},
          "result", "spectra_daily.csv, indices_daily.csv",
          "Per-band reference counts (median over tiles and days, " + REF_WINDOW[0] + " to " + REF_WINDOW[1] +
          ") and the 2nd to 98th percentile of each index over all tiles and days. Index images divide each pixel's "
          "counts by these reference counts, as the index stage does.")


# Word "Symbol" font characters (stored as U+F000 + Symbol code) and their Unicode meaning
SYMBOL_FONT = {
    "\uf02d": "-", "\uf02b": "+", "\uf03d": "=", "\uf0b4": "\u00d7", "\uf0b8": "\u00f7", "\uf0b1": "\u00b1",
    "\uf0a3": "\u2264", "\uf0b3": "\u2265", "\uf0bb": "\u2248", "\uf0ae": "\u2192", "\uf0ac": "\u2190",
    "\uf0d6": "\u221a", "\uf0d7": "\u00b7", "\uf0b7": "\u2022", "\uf0e5": "\u2211", "\uf053": "\u03a3",
    "\uf044": "\u0394", "\uf057": "\u03a9", "\uf061": "\u03b1", "\uf062": "\u03b2", "\uf067": "\u03b3",
    "\uf064": "\u03b4", "\uf06c": "\u03bb", "\uf06d": "\u03bc", "\uf070": "\u03c0", "\uf072": "\u03c1",
    "\uf073": "\u03c3", "\uf071": "\u03b8", "\uf0b0": "\u00b0",
}


def clean(s: str) -> str:
    """Word 'Symbol' font characters arrive as private-use code points; map them to real Unicode."""
    s = s or ""
    for k, v in SYMBOL_FONT.items():
        s = s.replace(k, v)
    s = re.sub(r"[\ue000-\uf8ff]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def block_catalog(docs: Path | None, out, names_present):
    """Index catalogue from BIFOR_Final_Indices_Reference.docx (formulas as written there) + reliability flags."""
    entries = {}
    src = None
    if docs:
        hits = [p for p in docs.glob("*.docx") if "Indices_Reference" in p.name]
        if hits:
            import docx
            src = hits[0].name
            d = docx.Document(hits[0])
            for t in d.tables:
                for r in t.rows:
                    cells = [clean(c.text) for c in r.cells]
                    if len(cells) < 6 or cells[0] in ("Index", "") or "," in cells[0]:
                        continue
                    links = [h.url for c in r.cells for pp in c.paragraphs for h in getattr(pp, "hyperlinks", []) if getattr(h, "url", None)]
                    name = {"REP-extra p": "REP-extrap"}.get(cells[0], cells[0])
                    e = entries.setdefault(name, {"label": name, "full": cells[1], "uses": [], "formula": cells[3], "reference": cells[4],
                                                  "link": links[0] if links else None})
                    e["uses"].append(cells[2])
    # map document names -> pipeline column names
    norm = lambda s: re.sub(r"[\s\uf053Σ]", "", s).lower()
    alias = {norm(k): v for k, v in {"NDI(704,665)": "NDI_704_665", "REP-LE": "REP_LE", "REP-extrap": "REP_extrap", "WI/WBI": "WI_WBI",
             "RVI/SR": "RVI_SR", "Red-edge dr": "Rededge_dr", "R755+R936 pair": "R755", "SCCI": "SCCCI"}.items()}
    cat = []
    for doc_name, e in entries.items():
        key = alias.get(norm(doc_name), doc_name.replace(" ", ""))
        if key == "R755":
            e = {**e, "label": "R755 (+R936 pair)"}
            cat.append({"key": "R936", **{**e, "label": "R936 (+R755 pair)"}})
        if key == "Rededge_dr":
            e = {**e, "label": "Red-edge Σdr"}
        cat.append({"key": key, **e})
    lit = literature_formulas(docs)
    for c in cat:
        c["literature_formula"] = lit.get(c["key"])
    keys = {c["key"] for c in cat}
    for n in names_present:                                     # pipeline columns not named in the document
        if n not in keys:
            cat.append({"key": n, "label": n, "full": "", "uses": [], "formula": "", "reference": "", "link": None})
    for c in cat:
        c["branches"] = [b for b, ks in BRANCHES.items() if c["key"] in ks]
        c["reliability"] = "unreliable" if c["key"] in UNRELIABLE else ("trusted" if c["key"] in TRUSTED else "use with care")
        c["computed"] = c["key"] in names_present
    write(out, "catalog.json", {"branches": BRANCH_LABEL, "entries": cat}, "reference", src or "pipeline code",
          "Formulas use the nearest real band centre (B00 665 nm ... B24 975 nm). 'unreliable' = denominator collapses in relative mode.")


def literature_formulas(docs: Path | None) -> dict:
    """Original (literature-wavelength) formulas from hyperspectral_indices_reference.pdf, keyed by pipeline column name."""
    if not docs:
        return {}
    p = next((x for x in docs.glob("*.pdf") if "hyperspectral_indices_reference" in x.name), None)
    if not p:
        return {}
    keymap = {"NDVI": "NDVI", "SR": "RVI_SR", "RDVI": "RDVI", "REIP": "REP_LE", "VOG1 / VOG2 / VOG3": "VOG1", "MTCI": "MTCI",
              "NDRE": "NDRE", "CIred-edge": "CIre", "CIre": "CIre", "NIRv": "NIRv", "kNDVI": "kNDVI", "EVI2": "EVI2", "WBI": "WI_WBI",
              "WI": "WI_WBI", "IRECI": "IRECI", "S2REP": "S2REP", "MCARI/OSAVI": None}
    out = {}
    for cells, uri in pdf_rows_with_links(p):
        if len(cells) >= 5 and cells[0] in keymap and keymap[cells[0]]:
            out.setdefault(keymap[cells[0]], {"name": cells[0], "formula": cells[3], "reference": cells[4], "url": uri})
    return out


def pdf_rows_with_links(path: Path):
    import pdfplumber
    rows = []
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            links = [((h["top"] + h["bottom"]) / 2, h["uri"]) for h in (pg.hyperlinks or []) if h.get("uri")]
            for tb in pg.find_tables():
                data = tb.extract()
                for cells, row in zip(data, tb.rows):
                    y0, y1 = row.bbox[1], row.bbox[3]
                    uri = next((u for y, u in links if y0 - 1 <= y <= y1 + 1), None)
                    rows.append(([clean(c or "") for c in cells], uri))
    return rows


def block_literature(docs: Path | None, out):
    if not docs:
        return
    items = []
    p = next((x for x in docs.glob("*.pdf") if "remote_sensing_literature" in x.name), None)
    if p:
        for cells, uri in pdf_rows_with_links(p):
            if len(cells) >= 5 and cells[0].isdigit():
                m = re.match(r"(.*?)\s*((?:[A-Z][\w&.,()' -]+)?\d{4})$", cells[2])
                year = re.findall(r"(19|20)\d{2}", cells[2])
                items.append({"group": "Hyperspectral remote sensing survey", "domain": cells[1], "title": cells[2],
                              "detail": cells[3], "url": uri, "year": int(re.search(r"(19|20)\d{2}(?!.*\d{4})", cells[2]).group(0)) if year else None})
    p = next((x for x in docs.glob("*.pdf") if "vegetation_literature_review" in x.name), None)
    if p:
        section = ""
        for cells, uri in pdf_rows_with_links(p):
            if cells and re.match(r"^\d\.\s", cells[0] or ""):
                section = re.sub(r"^\d\.\s*", "", cells[0]); continue
            if len(cells) >= 4 and (cells[0] or "").isdigit():
                y = re.search(r"(19|20)\d{2}", cells[1])
                items.append({"group": "Canopy stress indicators", "domain": section, "title": cells[1], "detail": cells[2], "url": uri,
                              "year": int(y.group(0)) if y else None})
    items += BIFOR_STUDIES
    write(out, "literature.json", items, "reference", "remote_sensing_literature.pdf, vegetation_literature_review.pdf",
          "Rows transcribed from the project's literature tables; links as embedded in the PDFs.")


# Transcribed from BIFoR_FYP_Verified_Relevance.pdf (findings as stated there, taken from each paper's abstract page).
BIFOR_STUDIES = [
    {"group": "BIFoR site studies", "domain": "Site infrastructure", "title": "Hart et al. 2019, Global Change Biology - FACE array characterisation",
     "detail": "3 elevated-CO2 arrays + 3 ambient-CO2 control arrays, each ~30 m diameter, running since 2017; target enrichment +150 µmol/mol, delivered accurately >=97% of the time.", "url": None, "year": 2019},
    {"group": "BIFoR site studies", "domain": "Site infrastructure", "title": "MacKenzie et al. 2021, Hydrological Processes - open environmental dataset",
     "detail": "Open high-frequency dataset: 7 weather parameters at 3 heights x 4 locations, soil moisture/temperature, stream hydrology and CO2 enrichment level (DOIs 10.25500/edata.bham.00000564 and 10.25500/edata.bham.00000836).", "url": "https://doi.org/10.25500/edata.bham.00000564", "year": 2021},
    {"group": "BIFoR site studies", "domain": "Spectral signal", "title": "Lee Jones et al. 2025, Trees - hyperspectral leaf reflectance under eCO2",
     "detail": "Seven years of eCO2 did not significantly change overall leaf reflectance in mature oaks, but PSRI was significantly higher under eCO2. PSRI needs ~500 nm and cannot be computed with this 665-975 nm sensor.", "url": None, "year": 2025},
    {"group": "BIFoR site studies", "domain": "Spectral signal", "title": "Gardner et al. 2022, Trees - chlorophyll across the canopy profile",
     "detail": "Over 5,000 in-situ chlorophyll measurements plus lab extractions: chlorophyll varies significantly with canopy height and season, independent of CO2 treatment - a confounder for pigment indices.", "url": None, "year": 2022},
    {"group": "BIFoR site studies", "domain": "Second modality", "title": "Hagan Brown et al. 2025, Global Change Biology - canopy thermal imaging",
     "detail": "Daily maximum canopy temperature averaged ~1.3 °C higher under eCO2 (21.5 ± 4.4 vs 22.8 ± 5.2 °C), attributed to reduced stomatal conductance.", "url": None, "year": 2025},
    {"group": "BIFoR site studies", "domain": "Structure", "title": "Norby et al. 2024, Nature Climate Change - woody biomass under eCO2",
     "detail": "Tree-ring analysis and canopy laser scanning showed increased woody biomass production under eCO2 over 7 years.", "url": None, "year": 2024},
    {"group": "BIFoR site studies", "domain": "Disease & pests", "title": "Foyer et al. 2025, Global Change Biology - 8-year synthesis",
     "detail": "Reports nascent ecosystem fragility (powdery mildew, herbivory), but susceptibility is unchanged in mature trees and increased only in seedlings.", "url": None, "year": 2025},
    {"group": "BIFoR site studies", "domain": "Disease & pests", "title": "Sanchez-Lucas et al. 2023, The Biochemical Journal - powdery mildew on oak seedlings",
     "detail": "Controlled environment, seedlings at ~400 vs ~1000 ppm CO2: eCO2 raised photosynthesis and shoot growth and increased susceptibility to Erysiphe alphitoides.", "url": None, "year": 2023},
    {"group": "BIFoR site studies", "domain": "Disease & pests", "title": "Roberts et al. 2022, Forests - insect herbivory",
     "detail": "Abscised leaves scanned to quantify leaf-area loss; leaf-level herbivory not significantly changed by eCO2 over 3 years.", "url": None, "year": 2022},
    {"group": "BIFoR site studies", "domain": "Disease & pests", "title": "Crowley et al. 2026, Agricultural and Forest Entomology - sycamore aphids",
     "detail": "Field counts and clip-cage experiments: aphid abundance increased under eCO2 for all three species, significant for Drepanosiphum platanoidis.", "url": None, "year": 2026},
]


def _current_facts(out: Path) -> list[tuple[str, str]]:
    """Replacements that bring numbers quoted from an earlier run in the literature review up to date with this run."""
    rep = []
    try:
        ph = json.loads((out / "phenology.json").read_text())["data"]
        gp = {g["camera"]: g for g in ph.get("gp_adj", []) if g["index"] == "WI_WBI"}
        fd = lambda s: f"{pd.Timestamp(s).day} {pd.Timestamp(s).strftime('%B')}"
        if {"245", "246"} <= set(gp):
            a, b = gp["245"], gp["246"]
            rep.append(("onset 4 May, 90% interval 24 April to 11 May",
                        f"onset {fd(a['onset_median'])} for camera 245 (90% interval {fd(a['onset_5pct'])} to {fd(a['onset_95pct'])}) and "
                        f"{fd(b['onset_median'])} for camera 246 ({fd(b['onset_5pct'])} to {fd(b['onset_95pct'])})"))
        fa = ph.get("factor_adj", [])
        if fa:
            sig = sum(r["moran_p"] <= 0.05 for r in fa)
            rep.append(("Ours was p <= 0.017 for all 28 index and camera combinations.",
                        f"Ours was significant (p at most 0.05) for {sig} of {len(fa)} index and camera combinations."))
    except Exception as e:
        print("  literature review: phenology facts not updated:", e)
    try:
        md = json.loads((out / "models.json").read_text())["data"]
        rows = [r for r in md["rows"] if r[0] == "daily"]
        if rows:
            med = lambda rr, i: float(np.median([r[i] for r in rr]))
            tr = [r for r in rows if r[1] in TRUSTED]
            l_all, r_all, l_tr, r_tr = med(rows, 5), med(rows, 6), med(tr, 5), med(tr, 6)
            beat = sum(r[5] > 0 for r in md["rows"]) / len(md["rows"])
            rep.append(("which matches our result: the LSTM beat persistence in 81% of cases but was practically tied with a linear model and failed on indices with a large sustained rise.",
                        f"which partly matches our result: the LSTM beat persistence in {beat:.0%} of forecasts; across all 36 indices a linear model on daily values did "
                        f"{'as well or better' if r_all >= l_all else 'slightly worse'} (median skill {r_all:+.2f} vs {l_all:+.2f} for the LSTM), "
                        f"while on the 14 trusted indices the LSTM was slightly ahead ({l_tr:+.2f} vs {r_tr:+.2f})."))
            rep.append(("Run on GPU (PyTorch), reported as a valid negative or neutral result.",
                        "Run on GPU (PyTorch) for all 36 indices with three input sets; reported as a modest result: small gains on the trusted indices, none across all 36."))
    except Exception as e:
        print("  literature review: model facts not updated:", e)
    rep += [("nine of our 35 indices", "nine of our 36 indices"), ("35 were implemented", "36 were implemented"),
            ("Run: 35 indices;", "Run: 36 indices;"), ("(about 660 to 951 nm)", "(665 to 975 nm)")]
    return rep


# Corrections to the literature review text (checked against the publisher, December 2026).
CORRECTIONS = [
    ("Hagan Brown, E. et al. (2025). The effect of elevated CO2 on hyperspectral leaf reflectance in mature trees. Trees",
     "Lee Jones, A., Gardner, A., Hayes, F., Pfrang, C. and Jeffers, E.S. (2025). The effect of elevated CO2 on hyperspectral leaf reflectance in mature trees. Trees, 39, 69"),
    ("the Hagan Brown et al. (2025) PSRI result", "the Lee Jones et al. (2025) PSRI result"),
]


def corrected(t: str) -> str:
    for a, b in CORRECTIONS:
        t = t.replace(a, b)
    return t


def block_litreview(docs: Path | None, out):
    """Related work, pipeline methods, open checks and references from the project's literature review (.docx)."""
    hits = [p for p in docs.glob("*.docx") if "Literature_Review" in p.name] if docs else []
    if not hits:
        print("  literature review skipped (no *Literature_Review*.docx)"); return
    import docx
    from docx.oxml.ns import qn
    d = docx.Document(hits[0])
    facts = _current_facts(out)
    applied = []
    def upd(t: str) -> str:
        t = corrected(clean(t))
        for a, b in facts:
            if a in t:
                t = t.replace(a, b); applied.append({"from": a, "to": b})
        return t
    heading, part = None, None
    themes, stages, verify, refs, paras = [], [], [], [], {}
    ti = 0
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            txt = clean("".join(t.text or "" for t in el.iter(qn("w:t"))))
            sty = el.find(".//" + qn("w:pStyle"))
            style = sty.get(qn("w:val")) if sty is not None else ""
            if not txt:
                continue
            if "Heading" in style:
                heading = txt
                if style.endswith("1"): part = txt
                if part and part.startswith("Part 1") and re.match(r"^1[A-E]\.", txt):
                    themes.append({"id": txt[:2], "title": txt[3:].strip(), "studies": []})
                continue
            if part and part.startswith("What could not be verified") and txt.startswith("\u2022"):
                verify.append(txt.lstrip("\u2022 ").strip())
            elif part == "References":
                refs.append(corrected(txt))
            elif txt.startswith("Taken together"):
                paras["summary"] = txt
            elif txt.startswith("The gap:"):
                paras["gap"] = txt.replace("The gap:", "").strip()
            elif txt.startswith("This review is organised"):
                paras["purpose"] = txt
            elif txt.startswith("How it was built"):
                paras["method"] = txt.replace("How it was built:", "").strip()
        elif el.tag == qn("w:tbl"):
            t = d.tables[ti]; ti += 1
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            head = rows[0][0]
            fields = [{"k": clean(r[0]), "v": upd(r[-1])} for r in rows[1:]]
            if part and part.startswith("Part 1") and themes:
                y = re.search(r"\((\d{4})\)|\b(19|20)\d{2}\b", head)
                year = int(y.group(1) or y.group(0)) if y else None
                themes[-1]["studies"].append({"citation": upd(head), "year": year,
                                              "verify": bool(re.search(r"VERIFY|not confirmed", head)), "fields": fields})
            elif part and part.startswith("Part 2"):
                m = re.match(r"Stage (\d+)\.\s*(.*)", clean(head))
                did = next((f["v"] for f in fields if f["k"].startswith("What we did")), "")
                status = "partial" if did.startswith("Run") and "not done" in did.lower() else "run" if did.startswith("Run") else "planned" if did.startswith("Planned") else "not used" if "not used" in head else "other"
                stages.append({"n": int(m.group(1)) if m else len(stages) + 1, "title": m.group(2) if m else clean(head),
                               "status": status, "fields": fields})
    summary = paras.get("summary", "")
    points = [clean(x).rstrip(";.").strip() for x in re.split(r"\(\d\)", summary)[1:]]
    points = [re.sub(r";?\s*and$", "", p).strip() for p in points]
    # the review's Part 3 (software stack) is not shown on the literature page
    verify = [v for v in verify if not re.search(r"MinIO|Celery", v)]
    refs = [r for r in refs if not r.startswith("Tool documentation consulted")]
    res = {"purpose": paras.get("purpose", ""), "method": paras.get("method", ""), "points": points, "gap": paras.get("gap", ""),
           "themes": themes, "stages": stages, "verify": verify, "references": refs,
           "updated": [dict(t) for t in {tuple(x.items()) for x in applied}]}
    write(out, "litreview.json", res, "reference", hits[0].name,
          "Transcribed from the project's literature review. Numbers quoted there from an earlier run are updated to this run (listed in 'updated').")


def block_groundtruth(docs: Path | None, out):
    if not docs:
        return
    hits = [p for p in docs.glob("*.docx") if "Ground_Truth" in p.name]
    if not hits:
        return
    import docx
    d = docx.Document(hits[0])
    section = ""
    items = []
    body = d.element.body
    for child in body.iterchildren():
        tag = child.tag.split("}")[1]
        if tag == "p":
            txt = clean("".join(t.text or "" for t in child.iter() if t.tag.endswith("}t")))
            if re.match(r"^(\d+(\.\d+)?)\.?\s", txt) and len(txt) < 140:
                section = txt
        elif tag == "tbl":
            t = docx.table.Table(child, d)
            for r in t.rows[1:]:
                cells = [clean(c.text) for c in r.cells]
                if len(cells) < 4 or not cells[1]:
                    continue
                src = cells[3]
                low = src.lower()
                status = ("confirmed" if low.startswith("confirmed") else "partly" if low.startswith("partly") else
                          "not confirmed" if low.startswith("not ") or "not confirmed" in low[:40] else
                          "internal" if low.startswith("internal") else "to confirm")
                items.append({"section": section, "item": cells[1], "why": cells[2], "source": src, "status": status})
    write(out, "groundtruth.json", items, "reference", hits[0].name,
          "Data the BIFoR team was asked for; status as assessed in the document against BIFoR's published sources.")


# ------------------------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analysis", required=True, type=Path)
    ap.add_argument("--prev-lstm", type=Path)
    ap.add_argument("--ablation", type=Path)
    ap.add_argument("--frames-from", type=Path, nargs="*", default=[], help="dataset folder(s) to read the example frames from")
    ap.add_argument("--docs", type=Path)
    ap.add_argument("--dense-lstm", type=Path, help="folder/zip with a newer dense LSTM run (lstm_results_*.csv); default: <analysis>/lstm_all_results.csv")
    ap.add_argument("--dense-note", help="one-line description of that dense run for the dashboard")
    ap.add_argument("--eval-dirs", type=Path, nargs="*", default=[], help="extra folders holding forecast_eval_*.csv (e.g. runs that include the LSTM)")
    ap.add_argument("--out", type=Path, default=ROOT / "public" / "data")
    ap.add_argument("--skip-factor", action="store_true", help="skip recomputing the factor curves (slowest step, ~1-2 min)")
    ap.add_argument("--frames-only", action="store_true",
                    help="only refresh the example frames and image_ref.json (index images); keeps every other file")
    a = ap.parse_args()
    for k in ("prev_lstm", "ablation", "dense_lstm", "docs"):
        if getattr(a, k) is not None and not getattr(a, k).exists():
            print(f"  --{k.replace('_', '-')} {getattr(a, k)} not found: skipped"); setattr(a, k, None)
    a.eval_dirs = [d for d in a.eval_dirs if d.exists()]
    A, out = a.analysis, a.out
    out.mkdir(parents=True, exist_ok=True)
    print("writing to", out)
    if a.frames_only:
        mp = out / "manifest.json"
        old = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {"files": {}}
        block_example_frames(A, out, [p for p in a.frames_from if p.exists()])
        block_image_ref(A, out)
        old["files"].update(MANIFEST)
        old["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
        mp.write_text(json.dumps(old, indent=1), encoding="utf-8")
        print("manifest.json updated:", ", ".join(MANIFEST))
        return
    summ = block_inventory(A, out)
    n_window = block_daily(A, out)
    block_shift(A, out)
    block_qc_checks(A, out)
    block_tiles(A, out)
    names, n_index_rows = block_indices(A, out, None)
    block_spectra(A, out)
    block_phenology(A, out)
    if not a.skip_factor:
        block_factor_curves(A, out)
    block_elevation(A, out)
    block_models(A, out, a.prev_lstm, a.ablation, a.eval_dirs, a.dense_lstm, a.dense_note)
    scene = block_example_frames(A, out, [p for p in a.frames_from if p.exists()])
    block_catalog(a.docs, out, [n["name"] for n in names])
    block_literature(a.docs, out)
    block_groundtruth(a.docs, out)
    block_litreview(a.docs, out)
    block_image_ref(A, out)
    tq = pd.read_csv(A / "tile_qc.csv", dtype={"camera": str})
    sp_rows = sum(1 for _ in open(A / "spectra_all.csv", encoding="utf-8")) - 1 if (A / "spectra_all.csv").exists() else None
    overview = {"inventory": summ, "window_frames": n_window, "indices": names, "index_rows": n_index_rows,
                "tiles_total": {c: int(len(g)) for c, g in tq.groupby("camera")}, "tiles_good": {c: int(g["good"].sum()) for c, g in tq.groupby("camera")},
                "spectra_rows": sp_rows, "scene_frames": scene}
    write(out, "overview.json", overview, "result", "inventory_v2.csv, tile_qc.csv, spectra_all.csv, analysis_frames.csv")
    (out / "manifest.json").write_text(json.dumps({"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                                                   "files": MANIFEST}, indent=1), encoding="utf-8")
    print("manifest.json written:", len(MANIFEST), "files")


if __name__ == "__main__":
    main()
