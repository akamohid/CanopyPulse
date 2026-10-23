#!/usr/bin/env python3
"""Time-series analysis of the canopy indices (input: indices_daily.csv from the pipeline).

  python ts_models.py gp   [indices_daily.csv] --index WI_WBI    Gaussian-process trend + onset date WITH uncertainty
  python ts_models.py lstm indices_daily.csv --index NDRE      GLOBAL multi-tile LSTM, early stopping, seeds, vs ridge + persistence
  python ts_models.py eval indices_daily.csv --index WI_WBI    rolling-origin forecast test: persistence, drift, Holt,
                                                               ridge-AR, Gaussian process, LSTM (GPU if available)
Needs: numpy pandas scipy scikit-learn matplotlib   (LSTM additionally: torch)
Why this design: ONE season (~150 days) is available, so a model must beat simple baselines under honest
rolling-origin validation before it is believed. `eval` shows whether the LSTM earns its complexity."""
import argparse, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import minimize
from sklearn.gaussian_process import GaussianProcessRegressor as GPR
from sklearn.gaussian_process.kernels import RBF, WhiteKernel, ConstantKernel as CK
from sklearn.linear_model import Ridge
warnings.filterwarnings("ignore")
BASE = pd.Timestamp("2026-01-01")
PROJ = r"D:\# Mohid-FYP\canopy"   # default project folder on this PC


def series(path, index, camera):
    d = pd.read_csv(path, dtype={"camera": str}, parse_dates=["day"])
    s = d[d.camera == camera].groupby("day")[index].median()
    s = s.reindex(pd.date_range(s.index.min(), s.index.max())).interpolate(limit_direction="both")
    return s


def gp_fit(t, y):
    mu, sd = y.mean(), y.std()
    k = CK(1.0) * RBF(20.0, (5, 80)) + WhiteKernel(0.05, (1e-4, 1.0))
    g = GPR(k, normalize_y=False, n_restarts_optimizer=2, random_state=0).fit(t[:, None], (y - mu) / sd)
    return g, mu, sd


# ------------------------------------------------------------------ gp: trend + onset with uncertainty
def pick_indices(a):
    """Explicit path wins. Otherwise use the sun-angle-adjusted daywise table (indices_daily_adj.csv) when it exists and holds
    this index, else the plain daily table."""
    if a.indices: return a.indices
    out = Path(a.outdir); adj, raw = out / "indices_daily_adj.csv", out / "indices_daily.csv"
    if a.data != "raw" and adj.exists() and a.index in pd.read_csv(adj, nrows=0).columns:
        print(f"[{a.index}] using the sun-angle-adjusted daywise table", flush=True); return str(adj)
    return str(raw)


def cmd_gp(a):
    a.indices = pick_indices(a)
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    rows, fig, ax = [], *plt.subplots(1, 2, figsize=(13, 4.2))
    for j, cam in enumerate(["245", "246"]):
        s = series(a.indices, a.index, cam)
        t = ((s.index - BASE).days).to_numpy(float)
        g, mu, sd = gp_fit(t, s.to_numpy(float))
        grid = np.arange(t.min(), t.max() + 1)
        m, st = g.predict(grid[:, None], return_std=True)
        draws = g.sample_y(grid[:, None], 400, random_state=1) * sd + mu
        ref = s[a.ref_start:a.ref_end]
        thr = ref.mean() + a.k * ref.std()                       # "clearly above the reference period"
        after = grid >= (pd.Timestamp(a.ref_end) - BASE).days
        on = []
        for k in range(draws.shape[1]):
            up = np.where((draws[:, k] > thr) & after)[0]
            if len(up): on.append(grid[up[0]])
        on = np.array(on)
        q = np.percentile(on, [5, 50, 95]) if len(on) else [np.nan] * 3
        day = lambda v: None if np.isnan(v) else (BASE + pd.Timedelta(days=float(v))).date()   # no draw crossed -> no onset
        rows.append({"camera": cam, "index": a.index, "onset_median": day(q[1]),
                     "onset_5pct": day(q[0]), "onset_95pct": day(q[2]),
                     "threshold": round(float(thr), 4), "draws_crossing": f"{len(on)}/400"})
        x = BASE + pd.to_timedelta(grid, unit="D")
        ax[j].plot(s.index, s.values, ".", ms=3, color="grey", label="daily median over tiles")
        ax[j].plot(x, m * sd + mu, lw=2, label="GP trend"); ax[j].fill_between(x, (m - 2 * st) * sd + mu, (m + 2 * st) * sd + mu, alpha=.25)
        ax[j].axhline(thr, ls="--", color="k", lw=.8); ax[j].set_title(f"camera {cam}: {a.index}")
        if len(on): ax[j].axvspan(BASE + pd.Timedelta(days=q[0]), BASE + pd.Timedelta(days=q[2]), color="m", alpha=.2, label="onset 90% interval")
        ax[j].legend(fontsize=8); ax[j].tick_params(axis="x", rotation=30)
    out = pd.DataFrame(rows); print(out.to_string(index=False))
    out.to_csv(Path(a.outdir) / f"gp_onset_{a.index}.csv", index=False); fig.tight_layout()
    fig.savefig(Path(a.outdir) / f"gp_trend_{a.index}.png", dpi=110); print("figure + csv written to", a.outdir)


# ------------------------------------------------------------------ eval: rolling-origin comparison
def holt(train, h):
    def sse(p):
        al, be = p; l, b, e = train[0], train[1] - train[0], 0.0
        for y in train[1:]:
            f = l + b; e += (y - f) ** 2; l2 = al * y + (1 - al) * f; b = be * (l2 - l) + (1 - be) * b; l = l2
        return e
    r = minimize(sse, [.5, .2], bounds=[(.01, 1), (.01, 1)], method="L-BFGS-B").x
    al, be = r; l, b = train[0], train[1] - train[0]
    for y in train[1:]:
        f = l + b; l2 = al * y + (1 - al) * f; b = be * (l2 - l) + (1 - be) * b; l = l2
    return l + h * b


def lstm_factory(device, L=14, hid=16, epochs=150):
    import torch, torch.nn as nn
    dev = torch.device(device if device != "auto" else ("cuda" if torch.cuda.is_available() else "cpu"))
    class Net(nn.Module):
        def __init__(s):
            super().__init__(); s.l = nn.LSTM(1, hid, batch_first=True); s.o = nn.Linear(hid, 1)
        def forward(s, x): return s.o(s.l(x)[0][:, -1])
    def fit(train, h):
        mu, sd = train.mean(), train.std() + 1e-9; z = (train - mu) / sd
        X = np.stack([z[i:i + L] for i in range(len(z) - L - h + 1)]); Y = np.array([z[i + L - 1 + h] - z[i + L - 1] for i in range(len(z) - L - h + 1)])
        if len(X) < 10: return None
        torch.manual_seed(0); net = Net().to(dev); opt = torch.optim.Adam(net.parameters(), 1e-2)
        Xt = torch.tensor(X, dtype=torch.float32, device=dev)[..., None]; Yt = torch.tensor(Y, dtype=torch.float32, device=dev)[:, None]
        for _ in range(epochs):
            opt.zero_grad(); loss = nn.functional.mse_loss(net(Xt), Yt); loss.backward(); opt.step()
        def pred(hist):
            x = torch.tensor(((hist[-L:] - mu) / sd)[None, :, None], dtype=torch.float32, device=dev)
            with torch.no_grad(): return float((net(x).item() + (hist[-1] - mu) / sd) * sd + mu)
        return pred
    return fit, str(dev)


def cmd_eval(a):
    a.indices = pick_indices(a)
    H = [1, 7, 14]
    lstm = None
    if not a.no_lstm:
        try: lstm, dev = lstm_factory(a.device); print("LSTM on device:", dev)
        except ImportError: print("torch not installed - LSTM skipped (see GPU notes)")
    res = []
    for cam in ["245", "246"]:
        y = series(a.indices, a.index, cam).to_numpy(float); n = len(y)
        t0 = (pd.Timestamp(a.test_from) - BASE).days
        cache = {}
        for o in range(t0, n - max(H)):
            tr = y[:o + 1]; t = np.arange(o + 1, dtype=float)
            g, mu, sd = gp_fit(t, tr) if (o - t0) % 3 == 0 or "gp" not in cache else cache["gp"]
            cache["gp"] = (g, mu, sd)
            for h in H:
                truth = y[o + h]; p = {"persistence": tr[-1]}
                p["drift14"] = tr[-1] + h * np.polyfit(np.arange(14), tr[-14:], 1)[0]
                p["holt"] = holt(tr[-60:], h)
                # direct ridge-AR on the last 7 values (trained on the past only)
                X = np.array([tr[i - 7:i] - tr[i - 1] for i in range(8, o + 1 - h)]); Yr = np.array([tr[i - 1 + h] - tr[i - 1] for i in range(8, o + 1 - h)])
                p["ridge_ar"] = tr[-1] + Ridge(alpha=1e-3).fit(X, Yr).predict((tr[-7:] - tr[-1])[None])[0] if len(X) > 10 else tr[-1]
                p["gp"] = g.predict(np.array([[o + h]]))[0] * sd + mu
                if lstm and (o - t0) % 7 == 0:
                    f = lstm(tr[-120:], h); p["lstm"] = f(tr) if f else tr[-1]
                for m, v in p.items(): res.append({"camera": cam, "model": m, "h": h, "o": o, "err": v - truth, "truth": truth})
    r = pd.DataFrame(res)
    if "lstm" in set(r.model):  # the LSTM is retrained only every 7th origin: score ALL models on those same origins
        r = r.merge(r[r.model == "lstm"][["camera", "h", "o"]].drop_duplicates(), on=["camera", "h", "o"])
    base = r[r.model == "persistence"].groupby(["camera", "h"]).apply(lambda x: np.sqrt((x.err ** 2).mean()))
    tab = r.groupby(["camera", "h", "model"]).err.agg(MAE=lambda e: e.abs().mean(), RMSE=lambda e: np.sqrt((e ** 2).mean()), n="size").reset_index()
    tab["skill_vs_persistence"] = [1 - row.RMSE / base[(row.camera, row.h)] for row in tab.itertuples()]
    tab = tab.round(4); print(f"\n{a.index}: rolling-origin test from {a.test_from} (skill > 0 beats 'tomorrow = today')")
    print(tab.pivot_table(index=["camera", "h"], columns="model", values="skill_vs_persistence").round(2).to_string())
    tab.to_csv(Path(a.outdir) / f"forecast_eval_{a.index}.csv", index=False); print("table ->", Path(a.outdir) / f"forecast_eval_{a.index}.csv")


# ------------------------------------------------------------------ lstm: global multi-tile model, honest validation
def make_windows(Z, C, L, H, S=None):
    """Z: (tiles, days) standardised; C: (days,) camera-wide standardised curve. Returns inputs (N,L,2), targets (N,len(H))
    = change over each horizon h, and the origin day of every window."""
    T, D = Z.shape; X, Y, O = [], [], []
    for o in range(L - 1, D - max(H)):
        ch = [Z[:, o - L + 1:o + 1], np.broadcast_to(C[o - L + 1:o + 1], (T, L))] + ([] if S is None else [S[:, o - L + 1:o + 1]])
        X.append(np.stack(ch, -1))
        Y.append(np.stack([Z[:, o + h] - Z[:, o] for h in H], -1)); O.append(np.full(T, o))
    return np.concatenate(X), np.concatenate(Y), np.concatenate(O)


def train_lstm(Xtr, Ytr, Xva, Yva, Xte, device="auto", seeds=3, epochs=200, patience=15, hid=32, lr=3e-3):
    """Trains the same small LSTM for several seeds with early stopping on a time-ordered validation block.
    Returns (preds (seeds,N,H), training curve of seed 0, device name)."""
    import torch, torch.nn as nn
    dev = torch.device(("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device)
    t = lambda a: torch.tensor(a, dtype=torch.float32, device=dev)
    Xtr_, Ytr_, Xva_, Yva_, Xte_ = map(t, (Xtr, Ytr, Xva, Yva, Xte))
    class Net(nn.Module):
        def __init__(s, i, h, o): super().__init__(); s.l = nn.LSTM(i, h, batch_first=True); s.o = nn.Linear(h, o)
        def forward(s, x): return s.o(s.l(x)[0][:, -1])
    preds, curve = [], None
    for sd in range(seeds):
        torch.manual_seed(sd); net = Net(Xtr.shape[-1], hid, Ytr.shape[-1]).to(dev)
        opt = torch.optim.Adam(net.parameters(), lr=lr, weight_decay=1e-4); best, bad, hist = (1e9, None), 0, []
        for ep in range(epochs):
            net.train(); perm = torch.randperm(len(Xtr_), device=dev); tl = 0.0
            for i in range(0, len(perm), 512):
                idx = perm[i:i + 512]; opt.zero_grad(); loss = nn.functional.mse_loss(net(Xtr_[idx]), Ytr_[idx]); loss.backward(); opt.step(); tl += loss.item() * len(idx)
            net.eval()
            with torch.no_grad(): vl = nn.functional.mse_loss(net(Xva_), Yva_).item()
            hist.append((tl / len(Xtr_), vl))
            if vl < best[0] - 1e-5: best, bad = (vl, {k: v.clone() for k, v in net.state_dict().items()}), 0
            else:
                bad += 1
                if bad >= patience: break
        net.load_state_dict(best[1]); net.eval()
        with torch.no_grad(): preds.append(net(Xte_).cpu().numpy())
        curve = curve or hist
    return np.stack(preds), curve, str(dev)


def cmd_lstm(a):
    import json, platform
    from sklearn.linear_model import Ridge
    H, L = [1, 7, 14], a.window
    a.indices = pick_indices(a)
    d = pd.read_csv(a.indices, dtype={"camera": str}, parse_dates=["day"]); rows, curves, dev_name = [], {}, "n/a"
    for cam in ["245", "246"]:
        G = d[d.camera == cam]
        Pd = G.pivot(index="day", columns="roi_id", values=a.index).sort_index(); full = pd.date_range(Pd.index.min(), Pd.index.max())
        Pd = Pd.reindex(full).interpolate(limit_direction="both"); Pd = Pd.loc[:, np.isfinite(Pd.to_numpy(float)).all(0)]   # drop tiles with undefined values
        P = Pd.to_numpy(float).T                                                                                         # (tiles, days)
        SS = None                                                                  # extra input channel: within-day frame spread (daywise detail table)
        if (not a.no_spread) and f"{a.index}_sd" in d.columns:
            Sd = G.pivot(index="day", columns="roi_id", values=f"{a.index}_sd").reindex(full)[Pd.columns].interpolate(limit_direction="both").to_numpy(float).T
            SS = np.where(np.isfinite(Sd), Sd, np.nanmedian(Sd))
        if len(P) < 10: print(f"camera {cam}: too few valid tiles for {a.index}, skipped"); continue
        for cut in a.cuts:
            c = (pd.Timestamp(cut) - BASE).days
            mu, sd = P[:, :c].mean(1, keepdims=True), P[:, :c].std(1, keepdims=True) + 1e-9
            Z = (P - mu) / sd; C = Z.mean(0)
            X, Y, O = make_windows(Z, C, L, H, None if SS is None else SS / sd); mh = max(H)
            if cut == a.cuts[0] and cam == "245": print(f"input channels: {X.shape[-1]} ({'own series, camera curve, within-day spread' if SS is not None else 'own series, camera curve'})", flush=True)
            tr, va, te = O < c - mh - 20, (O >= c - mh - 20) & (O < c - mh), (O >= c) & (O < c + 14)
            if te.sum() == 0 or tr.sum() < 500: print(f"camera {cam} cut {cut}: not enough data, skipped"); continue
            print(f"camera {cam} cut {cut}: train {tr.sum()} / val {va.sum()} / test {te.sum()} windows", flush=True)
            pred = {"persistence": np.zeros((te.sum(), len(H)))}
            pred["ridge_ar"] = Ridge(alpha=1.0).fit(X[tr].reshape(tr.sum(), -1), Y[tr]).predict(X[te].reshape(te.sum(), -1))
            if not a.no_lstm:
                pl, cur, dev_name = train_lstm(X[tr], Y[tr], X[va], Y[va], X[te], a.device, a.seeds, hid=a.hidden)
                curves[(cam, cut)] = cur
            for m, p in ([(k, v[None]) for k, v in pred.items()] + ([("lstm", pl)] if not a.no_lstm else [])):
                for j, h in enumerate(H):
                    rm = [float(np.sqrt(((q[:, j] - Y[te][:, j]) ** 2).mean())) for q in p]
                    rows.append({"camera": cam, "cut": cut, "model": m, "h": h, "rmse": np.mean(rm), "rmse_sd_over_seeds": np.std(rm), "n_test": int(te.sum())})
    r = pd.DataFrame(rows)
    if r.empty: print("no results for", a.index); return
    r.insert(0, "index", a.index)
    base = r[r.model == "persistence"].set_index(["camera", "cut", "h"]).rmse
    r["skill_vs_persistence"] = [1 - x.rmse / base[(x.camera, x.cut, x.h)] for x in r.itertuples()]
    r.round(4).to_csv(Path(a.outdir) / f"lstm_results_{a.index}.csv", index=False)
    print(f"\n{a.index}: skill vs persistence (>0 = better than 'tomorrow = today'), per forecast start date")
    print(r.pivot_table(index=["camera", "cut", "h"], columns="model", values="skill_vs_persistence").round(2).to_string())
    print("\naverage over start dates"); print(r.groupby(["camera", "h", "model"]).skill_vs_persistence.mean().unstack().round(2).to_string())
    info = {"index": a.index, "window": L, "hidden": a.hidden, "seeds": a.seeds, "cuts": a.cuts, "device": dev_name, "python": platform.python_version()}
    try:
        import torch; info.update(torch=torch.__version__, cuda=torch.cuda.is_available(), gpu=torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")
    except ImportError: info["torch"] = "not installed"
    (Path(a.outdir) / f"lstm_run_info_{a.index}.json").write_text(json.dumps(info, indent=1))
    if curves and not a.no_plot:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        fig, ax = plt.subplots(2, max(1, len(a.cuts)), figsize=(4 * len(a.cuts), 6), squeeze=False)
        for (cam, cut), h in curves.items():
            i, j = ["245", "246"].index(cam), a.cuts.index(cut); ax[i, j].plot([x[0] for x in h], label="train"); ax[i, j].plot([x[1] for x in h], label="validation")
            ax[i, j].set_title(f"cam {cam}, start {cut}", fontsize=9); ax[i, j].set_yscale("log"); ax[i, j].legend(fontsize=7)
        fig.tight_layout(); fig.savefig(Path(a.outdir) / f"lstm_training_curves_{a.index}.png", dpi=110)
    print("files written to", a.outdir)


if __name__ == "__main__":
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("gp", cmd_gp), ("eval", cmd_eval), ("lstm", cmd_lstm)):
        s = sub.add_parser(name); s.add_argument("indices", nargs="?", default=None); s.add_argument("--index", default="WI_WBI"); s.add_argument("--outdir", default=PROJ)
        s.set_defaults(fn=fn); s.add_argument("--data", choices=["auto", "raw", "adj"], default="auto", help="auto = adjusted daywise table when available")
        if name == "gp":
            s.add_argument("--ref-start", default="2026-03-15"); s.add_argument("--ref-end", default="2026-04-15"); s.add_argument("--k", type=float, default=3.0)
        elif name == "eval":
            s.add_argument("--test-from", default="2026-04-10"); s.add_argument("--no-lstm", action="store_true"); s.add_argument("--device", default="auto")
        else:
            s.add_argument("--device", default="auto"); s.add_argument("--seeds", type=int, default=3); s.add_argument("--window", type=int, default=14)
            s.add_argument("--hidden", type=int, default=32); s.add_argument("--no-lstm", action="store_true"); s.add_argument("--no-plot", action="store_true")
            s.add_argument("--no-spread", action="store_true", help="do not add the within-day spread as an input channel")
            s.add_argument("--cuts", nargs="+", default=["2026-04-10", "2026-04-22", "2026-05-04", "2026-05-14"])
    a = p.parse_args(); a.fn(a)
