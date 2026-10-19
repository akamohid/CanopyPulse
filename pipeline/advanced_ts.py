#!/usr/bin/env python3
"""Advanced time-series analysis of the canopy indices (input: indices_daily.csv).

  python advanced_ts.py                                   (defaults to D:\\# Mohid-FYP\\canopy, 6 trusted indices)
  python advanced_ts.py run indices_daily.csv --indices-list WI_WBI NDRE --outdir out

MODEL (per camera and index), tiles i = 1..N, days t:   y_it = mu_i + lambda_i * f_t + e_it
  f_t      shared scene factor = TREND (level + slope) + a short-memory AR(1) "weather" deviation + small noise, fitted by a
           Kalman filter/smoother; all noise parameters are estimated by maximum likelihood, so the 95% bands are data-driven.
           It mixes canopy change with sky/illumination/exposure and cannot be separated without weather or calibration.
  lambda_i how strongly tile i amplifies the scene signal (median = 1). A shared illumination effect cannot create
           differences in lambda, so loadings and zones are the illumination-robust result.
  onset    first day the smoothed slope's 95% lower bound stays > 0 for >= 5 days (after 1 April).
DAYWISE DETAIL: if the input has <index>_sd and n_frames columns (written by intraday_ts.py), each tile-day is weighted by its own
       sampling variance (frame spread / frames), so noisy or thinly observed days count less. Run on indices_daily.csv (tag raw)
       and on indices_daily_adj.csv (tag adj, sun-angle corrected) to see what the correction changes.
ZONES: k-means on (loading, late-season residual slope), k by silhouette, one pass of spatial majority vote, and a
       Moran's I permutation test of the loadings (is the spatial pattern real or random?).
Needs: numpy pandas scipy scikit-learn matplotlib."""
import argparse, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import minimize
from scipy.spatial import cKDTree
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
warnings.filterwarnings("ignore")
PROJ = r"D:\# Mohid-FYP\canopy"
BASE = pd.Timestamp("2026-01-01")
DEFAULT_INDICES = ["WI_WBI", "NDRE", "NDVI", "CIre", "SR705", "Ctr2"]   # trusted without calibration


def kalman(y, h, T, Q, Z, a, P, smooth=False):
    """General Kalman filter (+ RTS smoother) for y_t = Z.state_t + noise(h_t)."""
    n = len(y); ap, Pp, at, Pt, ll = [], [], [], [], 0.0
    for t in range(n):
        ap.append(a); Pp.append(P)
        F = Z @ P @ Z + h[t]; e = y[t] - Z @ a; K = P @ Z / F
        a = a + K * e; P = P - np.outer(K, Z @ P); ll += -0.5 * (np.log(2 * np.pi * F) + e * e / F)
        at.append(a); Pt.append(P); a = T @ a; P = T @ P @ T.T + Q
    if not smooth: return ll
    ap, Pp, at, Pt = map(np.array, (ap, Pp, at, Pt)); As, Ps = at.copy(), Pt.copy()
    for t in range(n - 2, -1, -1):
        J = Pt[t] @ T.T @ np.linalg.inv(Pp[t + 1]); As[t] = at[t] + J @ (As[t + 1] - ap[t + 1]); Ps[t] = Pt[t] + J @ (Ps[t + 1] - Pp[t + 1]) @ J.T
    return ll, As, Ps


def structural(th, h, y):
    """Trend (level + slope) + AR(1) 'weather' deviation + observation noise c*h_t. th = log q_level, log q_slope, log sd_weather, log c, logit phi."""
    th = np.clip(th, [-40, -40, -30, -3, -6], [5, 5, 5, 6, 6]); q1, q2, sx, c = np.exp(th[:4]); phi = 0.99 / (1 + np.exp(-th[4]))
    T = np.array([[1, 1, 0], [0, 1, 0], [0, 0, phi]]); Q = np.diag([q1, q2, sx ** 2]); Z = np.array([1., 0., 1.])
    P0 = np.diag([10 * np.var(y) + 1e-6, 10 * np.var(np.diff(y)) + 1e-9, sx ** 2 / (1 - phi ** 2)])
    return T, Q, Z, np.array([y[0], 0., 0.]), P0, c * h, (q1, q2, sx, c, phi)


def fit_factor(Z, E2=None):
    """Z: tiles x days (centred). E2: optional tiles x days sampling variance of each tile-day value (within-day frame spread / n),
    so noisy or sparsely observed days get less weight. Returns factor f, its per-day variance, loadings (median 1), residual variances."""
    E2 = np.zeros_like(Z) if E2 is None else E2
    f0 = np.median(Z, axis=0)
    lam = Z @ f0 / (f0 @ f0)                                   # OLS loading of every tile on a first factor guess
    for _ in range(3):                                         # alternate: weighted GLS factor <-> loadings
        R = Z - np.outer(lam, f0); s2 = np.maximum(R.var(1), 1e-12); V = s2[:, None] + E2
        f0 = ((lam[:, None] / V) * Z).sum(0) / (lam[:, None] ** 2 / V).sum(0); lam = Z @ f0 / (f0 @ f0)
    scale = np.median(lam); lam, f0 = lam / scale, f0 * scale  # identify: median loading = 1
    R = Z - np.outer(lam, f0); s2 = np.maximum(R.var(1), 1e-12)
    return f0, 1.0 / (lam[:, None] ** 2 / (s2[:, None] + E2)).sum(0), lam, s2, R


def moran(x, xy, k=4, perms=999, seed=0):
    nb = cKDTree(xy).query(xy, k=k + 1)[1][:, 1:]; z = (x - x.mean()) / x.std()
    stat = lambda zz: float((zz[:, None] * zz[nb]).mean())
    obs = stat(z); rng = np.random.default_rng(seed)
    p = (1 + sum(stat(rng.permutation(z)) >= obs for _ in range(perms))) / (perms + 1)
    return obs, p, nb


def analyse(d, index, cam, a):
    g = d[d.camera == cam]
    P = g.pivot(index="day", columns="roi_id", values=index).sort_index()
    P = P.reindex(pd.date_range(P.index.min(), P.index.max())).interpolate(limit_direction="both")
    P = P.loc[:, np.isfinite(P).all()]
    meta = g.drop_duplicates("roi_id").set_index("roi_id").loc[P.columns, ["cx", "cy"]]
    Y = P.to_numpy(float).T; days = P.index
    Z = Y - Y[:, (days >= a.ref_start) & (days <= a.ref_end)].mean(1, keepdims=True)
    E2 = None
    if f"{index}_sd" in g.columns and "n_frames" in g.columns:       # richer daywise table (from intraday_ts.py): use frame spread
        sd = g.pivot(index="day", columns="roi_id", values=f"{index}_sd").reindex(P.index)[P.columns]
        nf = g.pivot(index="day", columns="roi_id", values="n_frames").reindex(P.index)[P.columns]
        se2 = (sd ** 2 / nf.clip(lower=1)).to_numpy(float).T; E2 = np.where(np.isfinite(se2), se2, np.nanmedian(se2))
    f, v, lam, s2, R = fit_factor(Z, E2)
    v0 = np.maximum(v, 1e-12); sd1 = np.var(np.diff(f)) + 1e-12; fs = np.std(f) + 1e-9
    def nll(th):
        T, Q, Z, a0, P0, h, _ = structural(th, v0, f); return -kalman(f, h, T, Q, Z, a0, P0)
    best = None                                                    # two starting points guard against a poor local optimum
    for x0 in ([np.log(sd1 * 1e-3), np.log(sd1 * 1e-5), np.log(fs * 0.1), 0.0, 1.0], [np.log(sd1 * 1e-2), np.log(sd1 * 1e-3), np.log(fs * 0.05), 1.0, 0.0]):
        o = minimize(nll, x0, method="Nelder-Mead", options={"maxiter": 900, "xatol": 1e-3, "fatol": 1e-4})
        if best is None or o.fun < best.fun: best = o
    T, Q, Z, a0, P0, h, (q1, q2, sx, c, phi) = structural(best.x, v0, f)
    _, As, Ps = kalman(f, h, T, Q, Z, a0, P0, smooth=True)
    level, slope = As[:, 0], As[:, 1]; lse, sse = np.sqrt(Ps[:, 0, 0]), np.sqrt(Ps[:, 1, 1])
    lo = slope - 1.96 * sse; ok = (lo > 0) & (days >= a.onset_from)
    run = np.convolve(ok.astype(int), np.ones(5, int), "valid") == 5
    onset = days[np.argmax(run)] if run.any() else pd.NaT
    # tile-specific late-season residual slope (illumination cancels): z-scored across tiles
    late = days >= a.late_start
    rs = np.array([np.polyfit(np.arange(late.sum()), R[i, late], 1)[0] for i in range(len(R))]); rz = (rs - rs.mean()) / rs.std()
    xy = meta.to_numpy(float); I, pI, nb = moran(lam, xy)
    X = np.c_[(lam - lam.mean()) / lam.std(), rz]; best = (-1, None, 2)
    for k in (2, 3, 4):
        lab = KMeans(k, n_init=10, random_state=0).fit_predict(X); sc = silhouette_score(X, lab)
        if sc > best[0]: best = (sc, lab, k)
    lab = best[1].copy()
    for _ in range(1):                                               # one pass of spatial majority vote
        lab = np.array([np.bincount(np.r_[lab[i], lab[nb[i]]]).argmax() for i in range(len(lab))])
    order = np.argsort([lam[lab == k].mean() for k in range(best[2])]); remap = {k: r for r, k in enumerate(order)}
    lab = np.array([remap[k] for k in lab])
    tiles = pd.DataFrame({"camera": cam, "index": index, "roi_id": P.columns, "cx": xy[:, 0], "cy": xy[:, 1], "loading": lam, "resid_slope_z": rz, "zone": lab})
    summ = {"camera": cam, "index": index, "tiles": len(lam), "onset_date": onset.date() if pd.notna(onset) else "none",
            "level_start": level[(days >= a.ref_start) & (days <= a.ref_end)].mean(), "level_end": level[-7:].mean(),
            "max_slope_per_day": slope.max(), "loading_sd": lam.std(), "moran_I": I, "moran_p": pI, "zones": best[2], "silhouette": best[0],
            "obs_noise_scale": c, "q_level": q1, "q_slope": q2, "weather_sd": sx, "weather_phi": phi}
    return summ, tiles, (days, f, level, lse, slope, sse, onset)


sfx = lambda a: f"_{a.tag}" if a.tag else ""


def figure(index, res, a):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 4, figsize=(19, 7.5))
    for r, (cam, (summ, tiles, ts)) in enumerate(res.items()):
        days, f, level, lse, slope, sse, onset = ts
        ax[r, 0].plot(days, f, ".", ms=3, color="grey", label="scene factor (GLS)"); ax[r, 0].plot(days, level, lw=2, label="smoothed level")
        ax[r, 0].fill_between(days, level - 1.96 * lse, level + 1.96 * lse, alpha=.25)
        ax[r, 1].plot(days, slope, lw=2, color="C1"); ax[r, 1].fill_between(days, slope - 1.96 * sse, slope + 1.96 * sse, alpha=.25, color="C1"); ax[r, 1].axhline(0, color="k", lw=.7)
        for k in (0, 1):
            if pd.notna(onset): ax[r, k].axvline(onset, color="m", ls="--", label=f"onset {onset.date()}")
            ax[r, k].legend(fontsize=7); ax[r, k].tick_params(axis="x", rotation=30)
        ax[r, 0].set_title(f"{index} camera {cam}: shared factor, 95% band", fontsize=9); ax[r, 1].set_title("rise rate per day, 95% band", fontsize=9)
        s1 = ax[r, 2].scatter(tiles.cx, tiles.cy, c=tiles.loading, s=420, marker="s", cmap="coolwarm"); plt.colorbar(s1, ax=ax[r, 2], shrink=.8)
        ax[r, 2].set_title(f"tile loading (Moran I {summ['moran_I']:.2f}, p {summ['moran_p']:.3f})", fontsize=9)
        s2 = ax[r, 3].scatter(tiles.cx, tiles.cy, c=tiles.zone, s=420, marker="s", cmap="viridis"); plt.colorbar(s2, ax=ax[r, 3], shrink=.8, ticks=range(summ["zones"]))
        ax[r, 3].set_title(f"{summ['zones']} phenology zones (0 = weakest response)", fontsize=9)
        for k in (2, 3): ax[r, k].set_xlim(0, 409); ax[r, k].set_ylim(217, 0); ax[r, k].set_aspect("equal")
    fig.tight_layout(); fig.savefig(Path(a.outdir) / f"factor_{index}{sfx(a)}.png", dpi=105); plt.close(fig)


def cmd_run(a):
    d = pd.read_csv(a.indices, dtype={"camera": str}, parse_dates=["day"]); S, T = [], []
    if any(c.endswith("_sd") for c in d.columns): print("using the within-day frame spread as measurement uncertainty (daywise detail table)")
    Path(a.outdir).mkdir(parents=True, exist_ok=True)
    for k in a.indices_list:
        if k not in d.columns: print(f"index {k} not found, skipped"); continue
        res = {cam: analyse(d, k, cam, a) for cam in ["245", "246"]}
        for cam, (s, t, _) in res.items(): S.append(s); T.append(t)
        if not a.no_plot: figure(k, res, a)
        print(f"{k:8s}", " | ".join(f"cam {c}: onset {r[0]['onset_date']}, Moran p {r[0]['moran_p']:.3f}, {r[0]['zones']} zones" for c, r in res.items()), flush=True)
    pd.DataFrame(S).round(5).to_csv(Path(a.outdir) / f"factor_summary{sfx(a)}.csv", index=False)
    pd.concat(T).round(4).to_csv(Path(a.outdir) / f"tile_factor_zones{sfx(a)}.csv", index=False)
    print(f"\nwritten: factor_summary{sfx(a)}.csv, tile_factor_zones{sfx(a)}.csv" + ("" if a.no_plot else f", factor_<index>{sfx(a)}.png"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("run"); s.add_argument("indices", nargs="?", default=PROJ + r"\indices_daily.csv")
    s.add_argument("--indices-list", nargs="+", default=DEFAULT_INDICES); s.add_argument("--outdir", default=PROJ)
    s.add_argument("--ref-start", default="2026-03-15"); s.add_argument("--ref-end", default="2026-04-15")
    s.add_argument("--onset-from", default="2026-04-01"); s.add_argument("--late-start", default="2026-05-01"); s.add_argument("--no-plot", action="store_true")
    s.add_argument("--tag", default="", help="suffix for output files, e.g. raw / adj")
    a = p.parse_args(); a = a if a.cmd else p.parse_args(["run"]); cmd_run(a)
