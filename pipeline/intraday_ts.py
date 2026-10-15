#!/usr/bin/env python3
"""STEP 2 - frame-level analysis: remove the sun-angle effect and build richer daywise tables.

  python intraday_ts.py                       (defaults: D:\\# Mohid-FYP\\canopy, 14 trusted indices)
  python intraday_ts.py --lat 52.80 --lon -2.30 --outdir out

Input : spectra_all.csv  (one row per tile per FRAME: ~23 frames/day in the 10:00-14:00 UTC window), band_map.json, tile_qc.csv
Idea  : the canopy does not change between 10:00 and 14:00, so every within-day change of an index is illumination.
        For each day the within-day slope of the index against solar elevation is measured (tile and day means removed);
        slopes from all days are pooled by elevation (robust weighted median) and integrated into a response curve h(elev).
        Every frame is then moved to ONE reference elevation:  y_adj = y - (h(elev) - h(ref_elev)).
        The morning/afternoon symmetry of the window keeps the slope free of slow time drifts (e.g. cloud, exposure).
Output: indices_daily_adj.csv   one row per tile-day: <index> (elevation-adjusted median), <index>_sd (within-day spread),
                                <index>_raw (unadjusted median), n_frames, elev_mean   -> feed to advanced_ts.py
        elevation_response.csv, elevation_summary.csv, elevation_<index>.png
CAVEAT: the correction assumes the elevation response does not depend on canopy state or sky condition; the within-day
        R2 and the before/after noise numbers in elevation_summary.csv show how much it explains. Site lat/lon below are approximate."""
import argparse, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import canopy_pipeline as cp
warnings.filterwarnings("ignore")
PROJ = r"D:\# Mohid-FYP\canopy"
BASE = pd.Timestamp("2026-01-01")
DEFAULT_INDICES = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5", "NIRv", "kNDVI"]


def solar_elevation(ts, lat, lon):
    """Solar elevation in degrees (NOAA approximation) for UTC timestamps; lon positive east."""
    ts = pd.DatetimeIndex(ts); doy = ts.dayofyear.to_numpy(float); hr = (ts.hour + ts.minute / 60 + ts.second / 3600).to_numpy(float)
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g)
           - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    ha = np.radians((hr * 60 + eqt + 4 * lon) / 4 - 180); la = np.radians(lat)
    return 90 - np.degrees(np.arccos(np.clip(np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha), -1, 1)))


def wmedian(v, w):
    o = np.argsort(v); v, w = v[o], w[o]; c = np.cumsum(w); return v[min(np.searchsorted(c, c[-1] / 2), len(v) - 1)]


def response(e, y, roi, dint, a):
    """Within-day slope of y on elevation, pooled by elevation -> (grid, slope h', curve h, n_days, within-day R2)."""
    gid = pd.factorize(roi.astype(np.int64) * 100000 + dint)[0]; cnt = np.bincount(gid)
    et = e - (np.bincount(gid, e) / cnt)[gid]; yt = y - (np.bincount(gid, y) / cnt)[gid]
    dd = dint - dint.min(); nd = dd.max() + 1; n = np.bincount(dd, minlength=nd)
    sxx = np.bincount(dd, et * et, nd); sxy = np.bincount(dd, et * yt, nd); eb = np.bincount(dd, e, nd) / np.maximum(n, 1)
    ok = (n > 0) & (sxx / np.maximum(n, 1) >= a.min_var)
    if ok.sum() < 10: return None
    beta, w, eb = sxy[ok] / sxx[ok], sxx[ok], eb[ok]
    edges = np.arange(np.floor(eb.min()), np.ceil(eb.max()) + a.bin, a.bin); cen, bs = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (eb >= lo) & (eb < hi)
        if m.sum() >= 3: cen.append(eb[m].mean()); bs.append(wmedian(beta[m], w[m]))
    if len(cen) < 2: return None
    grid = np.arange(np.floor(e.min()) - 1, np.ceil(e.max()) + 1 + 1e-9, 0.25)
    hp = pd.Series(np.interp(grid, cen, bs)).rolling(max(1, int(a.smooth / 0.25)), center=True, min_periods=1).mean().to_numpy()
    h = np.concatenate([[0.0], np.cumsum((hp[1:] + hp[:-1]) / 2 * 0.25)])
    ht = np.interp(e, grid, h); ht = ht - (np.bincount(gid, ht) / cnt)[gid]
    r2 = 1 - np.var(yt - ht) / np.var(yt) if np.var(yt) > 0 else np.nan
    return grid, hp, h, int(ok.sum()), float(r2)


def run(a):
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    wl = cp.load_band_map(str(out / "band_map.json")); bands = [f"med_b{i:02d}" for i in range(25)]
    keep = set(["camera", "roi_id", "timestamp", "cx", "cy", "array_id", "treatment"] + bands)
    df = pd.read_csv(a.spectra, usecols=lambda c: c in keep, dtype={"camera": str}, parse_dates=["timestamp"])
    df = df[df.roi_id != -1]
    qc = out / "tile_qc.csv"
    if qc.exists():
        q = pd.read_csv(qc, dtype={"camera": str}); df = df.merge(q[q.good][["camera", "roi_id"]], on=["camera", "roi_id"])
    print(f"{len(df)} tile-frame rows, {df.roi_id.nunique()} tile ids, {df.timestamp.dt.normalize().nunique()} days", flush=True)
    df["elev"] = solar_elevation(df.timestamp, a.lat, a.lon); df["day"] = df.timestamp.dt.normalize()
    ref = df[(df.day >= a.ref_start) & (df.day <= a.ref_end)].groupby("camera")[bands].median()
    for cam in df.camera.unique():                                        # same relative scaling as the daily index stage
        m = (df.camera == cam).to_numpy(); df.loc[m, bands] = a.ref_reflectance * df.loc[m, bands].to_numpy(float) / ref.loc[cam].to_numpy(float)
    ind = cp.compute_indices(df.reset_index(drop=True), wl)[a.indices_list]
    df = pd.concat([df.reset_index(drop=True)[["camera", "roi_id", "day", "elev", "timestamp"] + [c for c in ("cx", "cy", "array_id", "treatment") if c in df.columns]], ind], axis=1)
    e0 = float(df.elev.median()) if a.ref_elev is None else a.ref_elev
    print(f"reference elevation {e0:.1f} deg; elevation range {df.elev.min():.1f}-{df.elev.max():.1f}", flush=True)
    daily, resp, summ, curves = [], [], [], {}
    for cam, Fc in df.groupby("camera"):
        Fc = Fc.copy(); e = Fc.elev.to_numpy(float); dint = (Fc.day - BASE).dt.days.to_numpy(np.int64); roi = Fc.roi_id.to_numpy()
        for k in a.indices_list:
            y = Fc[k].to_numpy(float); m = np.isfinite(y); Fc[k + "_raw"] = y
            r = response(e[m], y[m], roi[m], dint[m], a)
            if r is None: print(f"camera {cam} {k}: not enough within-day data, left unadjusted"); continue
            grid, hp, h, nd, r2 = r; Fc[k] = y - (np.interp(e, grid, h) - np.interp(e0, grid, h)); curves[(cam, k)] = (grid, hp, h)
            resp += [{"camera": cam, "index": k, "elev": g, "slope_per_deg": s, "h": hh} for g, s, hh in zip(grid[::4], hp[::4], h[::4])]
            summ.append({"camera": cam, "index": k, "days_used": nd, "within_day_R2": r2})
        agg = {"elev": "mean", "timestamp": "size"}
        for k in a.indices_list: agg[k] = ["median", "std"]; agg[k + "_raw"] = "median"
        G = Fc.groupby(["roi_id", "day"]).agg(agg); G.columns = ["elev_mean" if c == ("elev", "mean") else "n_frames" if c[0] == "timestamp"
                                                                  else c[0] + ("_sd" if c[1] == "std" else "") for c in G.columns]
        G = G.reset_index(); G.insert(0, "camera", cam)
        meta = Fc.drop_duplicates("roi_id")[["roi_id"] + [c for c in ("cx", "cy", "array_id", "treatment") if c in Fc.columns]]
        daily.append(G.merge(meta, on="roi_id"))
    D = pd.concat(daily); D["day"] = pd.to_datetime(D["day"])
    D.round(5).to_csv(out / "indices_daily_adj.csv", index=False)
    pd.DataFrame(resp).round(5).to_csv(out / "elevation_response.csv", index=False)
    # headline numbers: how much of the seasonal change and of the day-to-day noise is sun angle?
    S = pd.DataFrame(summ)
    for i, r in S.iterrows():
        g = D[D.camera == r.camera].groupby("day")[[r["index"], r["index"] + "_raw"]].median()
        st = (g.index >= a.ref_start) & (g.index <= a.ref_end); ch = lambda s: s.iloc[-14:].median() - s[st].median()
        cr, ca = ch(g[r["index"] + "_raw"]), ch(g[r["index"]])
        noise = lambda s: float((s - s.rolling(7, center=True, min_periods=3).median()).std())
        S.loc[i, ["season_change_raw", "season_change_adj", "share_due_to_sun_angle", "daily_noise_raw", "daily_noise_adj", "noise_reduction_pct"]] = [
            cr, ca, (1 - ca / cr) if abs(cr) > 1e-9 else np.nan, noise(g[r["index"] + "_raw"]), noise(g[r["index"]]), 100 * (1 - noise(g[r["index"]]) / noise(g[r["index"] + "_raw"]))]
    S.round(4).to_csv(out / "elevation_summary.csv", index=False)
    print("\n" + S[["camera", "index", "days_used", "within_day_R2", "share_due_to_sun_angle", "noise_reduction_pct"]].round(3).to_string(index=False))
    if not a.no_plot:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        for k in a.indices_list:
            fig, ax = plt.subplots(1, 2, figsize=(12, 4))
            for cam in sorted(D.camera.unique()):
                if (cam, k) in curves: ax[0].plot(curves[(cam, k)][0], curves[(cam, k)][2], label=f"camera {cam}")
                g = D[D.camera == cam].groupby("day")[[k, k + "_raw"]].median(); ax[1].plot(g.index, g[k + "_raw"], lw=1, ls="--", label=f"{cam} raw"); ax[1].plot(g.index, g[k], lw=1.8, label=f"{cam} sun-angle adjusted")
            ax[0].set_title(f"{k}: response to solar elevation (relative, deg)"); ax[0].set_xlabel("solar elevation (deg)"); ax[0].legend(fontsize=8)
            ax[1].set_title("camera-wide daily median"); ax[1].legend(fontsize=7); ax[1].tick_params(axis="x", rotation=30)
            fig.tight_layout(); fig.savefig(out / f"elevation_{k}.png", dpi=105); plt.close(fig)
    print("\nwritten: indices_daily_adj.csv, elevation_response.csv, elevation_summary.csv" + ("" if a.no_plot else ", elevation_<index>.png"))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--spectra", default=PROJ + r"\spectra_all.csv"); p.add_argument("--outdir", default=PROJ)
    p.add_argument("--indices-list", nargs="+", default=DEFAULT_INDICES)
    p.add_argument("--lat", type=float, default=52.80, help="site latitude (approximate default - set the exact value)")
    p.add_argument("--lon", type=float, default=-2.30, help="site longitude, east positive (approximate default)")
    p.add_argument("--ref-start", default="2026-03-15"); p.add_argument("--ref-end", default="2026-04-15"); p.add_argument("--ref-reflectance", type=float, default=0.3)
    p.add_argument("--ref-elev", type=float, default=None, help="elevation (deg) every frame is moved to; default = median of all frames")
    p.add_argument("--bin", type=float, default=4.0, help="elevation bin width for pooling day slopes"); p.add_argument("--smooth", type=float, default=6.0)
    p.add_argument("--min-var", type=float, default=1.0, help="minimum within-day elevation variance (deg^2) for a day to be used")
    p.add_argument("--no-plot", action="store_true"); run(p.parse_args())
