#!/usr/bin/env python3
"""Multimodal forecasting: hyperspectral tile series + BIFoR weather and soil drivers.

  python multimodal.py run --outdir OUT --index WI_WBI        one index, every model, every forecast start date
  python multimodal.py all --outdir OUT                       the 14 trusted indices, then one merged table
  python multimodal.py run --outdir OUT --index NDRE --ablate also retrain with each driver group left out

Same honest protocol as `ts_models.py lstm` (same windows, start dates, horizons, persistence baseline), so the
numbers line up with the existing forecasting results. Models:
  persistence        tomorrow = today
  ridge_ar           ridge on the tile's own past and the camera curve (the existing baseline, penalty 1)
  ridge_ar_tuned     the same with the penalty chosen on the validation block (the fair reference for the rest)
  ridge_mm           + past weather and soil (penalty tuned the same way)
  ridge_mm_future    + the observed weather of the forecast days (stands in for a perfect weather forecast)
  lstm               the existing LSTM (spectral inputs only)
  lstm_mm            the same LSTM with weather and soil channels (early fusion)
  fusion             two branches: LSTM over the past (spectral + drivers) and a dense branch over the forecast
                     days' weather, joined before the output (late fusion)
Driver groups: sky (clearness, air vapour), heat (daily warmth above 5 C), water (VPD, rain, daily change of soil
moisture and day-time drawdown at 20 cm); optional trend (accumulated warmth, day length, soil moisture level). Inputs come from bifor_data.py ingest (drivers_daily.csv, soil_site_daily.csv).
Every model is compared with ridge_ar_tuned by a bootstrap over forecast days, so a gain is reported with an interval.
Needs: numpy pandas scikit-learn; torch for the three neural models (--no-deep skips them)."""
import argparse, json, platform, sys
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE.parent / "analysis-output"     # where run_all.ps1 puts the results
sys.path.insert(0, str(HERE))
from ts_models import train_lstm, BASE   # noqa: E402  same LSTM and day zero as ts_models.py

H = [1, 7, 14]
CUTS = ["2026-04-10", "2026-04-22", "2026-05-04", "2026-05-14"]
TRUSTED = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5",
           "NIRv", "kNDVI"]
GROUPS = {"sky": ["clearness_win", "vap_win"],
          "heat": ["gdd_inc"],
          "water": ["VPD_max", "rain", "d_soil_vwc_20cm", "soil_drawdown_20cm"],
          "trend": ["gdd5", "photoperiod_h", "soil_vwc_20cm"]}
DEFAULT_GROUPS = ["sky", "heat", "water"]   # "trend" holds slow, season-long drivers: values after the forecast start
                                            # lie outside anything seen in training, so it is off unless asked for
ALPHAS = [0.1, 1, 10, 100, 1000, 10000]


def say(*a):
    print(*a, flush=True)


def pick(out, data):
    """auto: sun-angle-adjusted table if present, else the plain daily table. The weather-adjusted table is only used
    on request (--data wadj), because there the sky effect has already been taken out."""
    files = {"raw": out / "indices_daily.csv", "adj": out / "indices_daily_adj.csv",
             "wadj": out / "indices_daily_wadj.csv"}
    if data != "auto":
        return files[data]
    return files["adj"] if files["adj"].exists() else files["raw"]


def driver_matrix(out, days, cols):
    """(days, k) matrix of driver values on the given dates; short gaps filled, drawdown on rainy days carried."""
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    soil = pd.read_csv(out / "soil_site_daily.csv", parse_dates=["day"])
    x = drv.merge(soil, on="day", how="left").set_index("day").sort_index()
    if "soil_vwc_20cm" in x:
        x["d_soil_vwc_20cm"] = x["soil_vwc_20cm"].diff()
    x = x.reindex(days)
    miss = [c for c in cols if c not in x]
    if miss:
        sys.exit(f"driver columns missing: {miss} (run bifor_data.py ingest first)")
    x = x[cols].interpolate(limit=7, limit_direction="both").ffill().bfill()
    return x.to_numpy(float)


def windows(Z, C, D, L, F):
    """Z (tiles, days) standardised index, C (days,) camera curve, D (days, k) standardised drivers.
    Returns past inputs (N, L, 2 + k), future drivers (N, F, k), targets (N, len(H)), origin day (N,)."""
    T, n = Z.shape; k = D.shape[1]
    X, Fu, Y, O = [], [], [], []
    for o in range(L - 1, n - max(H)):
        past = [Z[:, o - L + 1:o + 1], np.broadcast_to(C[o - L + 1:o + 1], (T, L))]
        past += [np.broadcast_to(D[o - L + 1:o + 1, j], (T, L)) for j in range(k)]
        X.append(np.stack(past, -1))
        Fu.append(np.broadcast_to(D[o + 1:o + 1 + F][None], (T, F, k)))
        Y.append(np.stack([Z[:, o + h] - Z[:, o] for h in H], -1)); O.append(np.full(T, o))
    return np.concatenate(X), np.concatenate(Fu), np.concatenate(Y), np.concatenate(O)


def train_fusion(Xtr, Ftr, Ytr, Xva, Fva, Yva, Xte, Fte, device="auto", seeds=3, epochs=200, patience=15, hid=32,
                 lr=3e-3):
    """Late fusion: LSTM over the past window, dense layer over the forecast days' drivers, joined by a small head.
    Same early stopping, seeds and batch size as train_lstm in ts_models.py."""
    import torch, torch.nn as nn
    dev = torch.device(("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device)
    t = lambda a: torch.tensor(np.ascontiguousarray(a), dtype=torch.float32, device=dev)
    Xtr_, Ftr_, Ytr_, Xva_, Fva_, Yva_, Xte_, Fte_ = map(t, (Xtr, Ftr, Ytr, Xva, Fva, Yva, Xte, Fte))

    class Net(nn.Module):
        def __init__(s, c_past, n_fut, h, o):
            super().__init__()
            s.enc = nn.LSTM(c_past, h, batch_first=True)
            s.fut = nn.Sequential(nn.Flatten(), nn.Linear(n_fut, h), nn.ReLU())
            s.head = nn.Sequential(nn.Linear(2 * h, h), nn.ReLU(), nn.Linear(h, o))

        def forward(s, x, f):
            return s.head(torch.cat([s.enc(x)[0][:, -1], s.fut(f)], 1))

    preds, curve = [], None
    for sd in range(seeds):
        torch.manual_seed(sd)
        net = Net(Xtr.shape[-1], Ftr.shape[1] * Ftr.shape[2], hid, Ytr.shape[-1]).to(dev)
        opt = torch.optim.Adam(net.parameters(), lr=lr, weight_decay=1e-4)
        best, bad, hist = (1e9, None), 0, []
        for ep in range(epochs):
            net.train(); perm = torch.randperm(len(Xtr_), device=dev); tl = 0.0
            for i in range(0, len(perm), 512):
                idx = perm[i:i + 512]; opt.zero_grad()
                loss = nn.functional.mse_loss(net(Xtr_[idx], Ftr_[idx]), Ytr_[idx]); loss.backward(); opt.step()
                tl += loss.item() * len(idx)
            net.eval()
            with torch.no_grad():
                vl = nn.functional.mse_loss(net(Xva_, Fva_), Yva_).item()
            hist.append((tl / len(Xtr_), vl))
            if vl < best[0] - 1e-5:
                best, bad = (vl, {k: v.clone() for k, v in net.state_dict().items()}), 0
            else:
                bad += 1
                if bad >= patience:
                    break
        net.load_state_dict(best[1]); net.eval()
        with torch.no_grad():
            preds.append(net(Xte_, Fte_).cpu().numpy())
        curve = curve or hist
    return np.stack(preds), curve, str(dev)


def ridge(Xtr, Ytr, Xte, alpha=1.0):
    return Ridge(alpha=alpha).fit(Xtr.reshape(len(Xtr), -1), Ytr).predict(Xte.reshape(len(Xte), -1))


def ridge_tuned(Xtr, Ytr, Xva, Yva, Xte):
    """Penalty chosen on the time-ordered validation block, then refit on train + validation."""
    f = lambda A: A.reshape(len(A), -1)
    best = min(ALPHAS, key=lambda al: ((Ridge(alpha=al).fit(f(Xtr), Ytr).predict(f(Xva)) - Yva) ** 2).mean())
    return Ridge(alpha=best).fit(np.r_[f(Xtr), f(Xva)], np.r_[Ytr, Yva]).predict(f(Xte)), best


def gain_vs(err, ref, model, h_idx, origin, n_boot=1000, seed=0):
    """Skill of `model` minus skill of `ref` (both against persistence) with a bootstrap over forecast days."""
    rng = np.random.default_rng(seed)
    days = np.unique(origin)
    by_day = {d: origin == d for d in days}
    def skill(e, p):
        return 1 - np.sqrt((e ** 2).mean()) / np.sqrt((p ** 2).mean())
    e_m, e_r, e_p = err[model][:, h_idx], err[ref][:, h_idx], err["persistence"][:, h_idx]
    point = skill(e_m, e_p) - skill(e_r, e_p)
    bs = []
    for _ in range(n_boot):
        pick_ = np.concatenate([np.where(by_day[d])[0] for d in rng.choice(days, len(days))])
        bs.append(skill(e_m[pick_], e_p[pick_]) - skill(e_r[pick_], e_p[pick_]))
    return point, np.percentile(bs, 5), np.percentile(bs, 95)


def run_index(a, index, drop_group=None):
    out = Path(a.outdir)
    src = Path(a.indices) if a.indices else pick(out, a.data)
    d = pd.read_csv(src, dtype={"camera": str}, parse_dates=["day"], low_memory=False)
    if index not in d:
        say(f"{index} not in {src.name}, skipped"); return pd.DataFrame(), pd.DataFrame()
    cols = [c for g, cs in GROUPS.items() if g in a.groups and g != drop_group for c in cs]
    L, F = a.window, max(H)
    rows, comp, dev = [], [], "n/a"
    for cam in ["245", "246"]:
        G = d[d.camera == cam]
        Pd = G.pivot(index="day", columns="roi_id", values=index).sort_index()
        full = pd.date_range(Pd.index.min(), Pd.index.max())
        Pd = Pd.reindex(full).interpolate(limit_direction="both")
        Pd = Pd.loc[:, np.isfinite(Pd.to_numpy(float)).all(0)]
        P = Pd.to_numpy(float).T
        if len(P) < 10:
            say(f"camera {cam}: too few valid tiles for {index}, skipped"); continue
        Draw = driver_matrix(out, full, cols)
        for cut in a.cuts:
            c = (pd.Timestamp(cut) - BASE).days - (full[0] - BASE).days      # position of the cut in this series
            mu, sd = P[:, :c].mean(1, keepdims=True), P[:, :c].std(1, keepdims=True) + 1e-9
            Z = (P - mu) / sd; C = Z.mean(0)
            dm, ds = Draw[:c].mean(0), Draw[:c].std(0) + 1e-9               # drivers scaled on the past only
            D = (Draw - dm) / ds
            X, Fu, Y, O = windows(Z, C, D, L, F); mh = max(H)
            tr, va, te = O < c - mh - 20, (O >= c - mh - 20) & (O < c - mh), (O >= c) & (O < c + 14)
            if te.sum() == 0 or tr.sum() < 500:
                say(f"camera {cam} cut {cut}: not enough data, skipped"); continue
            sp = slice(0, 2)                                                 # spectral channels only
            pred = {"persistence": np.zeros((te.sum(), len(H)))[None]}
            pred["ridge_ar"] = ridge(X[tr][..., sp], Y[tr], X[te][..., sp])[None]      # existing baseline, alpha 1
            pred["ridge_ar_tuned"] = ridge_tuned(X[tr][..., sp], Y[tr], X[va][..., sp], Y[va], X[te][..., sp])[0][None]
            if cols:
                pred["ridge_mm"] = ridge_tuned(X[tr], Y[tr], X[va], Y[va], X[te])[0][None]
                both = lambda m: np.concatenate([X[m].reshape(m.sum(), -1), Fu[m].reshape(m.sum(), -1)], 1)
                pred["ridge_mm_future"] = ridge_tuned(both(tr), Y[tr], both(va), Y[va], both(te))[0][None]
            if not a.no_deep:
                pl, _, dev = train_lstm(X[tr][..., sp], Y[tr], X[va][..., sp], Y[va], X[te][..., sp], a.device,
                                        a.seeds, hid=a.hidden)
                pred["lstm"] = pl
                if cols:
                    pred["lstm_mm"], _, _ = train_lstm(X[tr], Y[tr], X[va], Y[va], X[te], a.device, a.seeds,
                                                       hid=a.hidden)
                    pred["fusion"], _, _ = train_fusion(X[tr], Fu[tr], Y[tr], X[va], Fu[va], Y[va], X[te], Fu[te],
                                                        a.device, a.seeds, hid=a.hidden)
            err = {m: p.mean(0) - Y[te] for m, p in pred.items()}            # seed-averaged forecast
            for m, p in pred.items():
                for j, h in enumerate(H):
                    rm = [float(np.sqrt(((q[:, j] - Y[te][:, j]) ** 2).mean())) for q in p]
                    rows.append({"camera": cam, "cut": cut, "model": m, "h": h, "rmse": np.mean(rm),
                                 "rmse_sd_over_seeds": np.std(rm), "n_test": int(te.sum())})
            for m in pred:
                if m in ("persistence", "ridge_ar_tuned"):
                    continue
                for j, h in enumerate(H):
                    g, lo, hi = gain_vs(err, "ridge_ar_tuned", m, j, O[te], n_boot=a.boot)
                    comp.append({"camera": cam, "cut": cut, "model": m, "h": h, "gain_vs_ridge_ar_tuned": g,
                                 "ci5": lo, "ci95": hi})
    r, cmp_ = pd.DataFrame(rows), pd.DataFrame(comp)
    if r.empty:
        return r, cmp_
    base = r[r.model == "persistence"].set_index(["camera", "cut", "h"]).rmse
    r["skill_vs_persistence"] = [1 - x.rmse / base[(x.camera, x.cut, x.h)] for x in r.itertuples()]
    for t in (r, cmp_):
        t.insert(0, "index", index); t.insert(1, "dropped_group", drop_group or "")
    say(f"\n{index}{' without ' + drop_group if drop_group else ''}: skill vs persistence, mean over start dates")
    say(r.groupby(["camera", "h", "model"]).skill_vs_persistence.mean().unstack().round(3).to_string())
    info = {"index": index, "source": src.name, "drivers": cols, "window": L, "hidden": a.hidden, "seeds": a.seeds,
            "cuts": a.cuts, "device": dev, "python": platform.python_version()}
    (out / f"{stem(a, 'run_info')}_{index}.json").write_text(json.dumps(info, indent=1))
    return r, cmp_


def stem(a, kind):
    return f"multimodal{'_' + a.tag if a.tag else ''}_{kind}"


def cmd_run(a, index=None):
    out = Path(a.outdir); index = index or a.index
    res, cmp_ = run_index(a, index)
    if a.ablate:
        for g in a.groups:
            r2, c2 = run_index(a, index, drop_group=g)
            res, cmp_ = pd.concat([res, r2]), pd.concat([cmp_, c2])
    if res.empty:
        return
    res.round(5).to_csv(out / f"{stem(a, 'results')}_{index}.csv", index=False)
    cmp_.round(5).to_csv(out / f"{stem(a, 'gain')}_{index}.csv", index=False)
    s = (cmp_[cmp_.dropped_group == ""].groupby(["camera", "h", "model"])[["gain_vs_ridge_ar_tuned", "ci5", "ci95"]]
         .mean())
    say("\ngain in skill over ridge_ar_tuned (mean over start dates; interval = bootstrap over forecast days)")
    say(s.round(3).to_string())


def cmd_all(a):
    out = Path(a.outdir)
    for k in a.indices_list:
        try:
            cmd_run(a, k)
        except SystemExit as e:
            say(f"skipped {k}: {e}")
    for kind in ("results", "gain"):
        st = stem(a, kind)
        parts = [pd.read_csv(out / f"{st}_{k}.csv") for k in a.indices_list if (out / f"{st}_{k}.csv").exists()]
        if parts:
            pd.concat(parts).to_csv(out / f"{st}_all.csv", index=False)
    say(f"merged -> {out / (stem(a, 'results') + '_all.csv')}, {out / (stem(a, 'gain') + '_all.csv')}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("run", cmd_run), ("all", cmd_all)):
        s = sub.add_parser(name); s.set_defaults(fn=fn)
        s.add_argument("--outdir", default=str(DEFAULT_OUT)); s.add_argument("--indices")
        s.add_argument("--data", choices=["auto", "raw", "adj", "wadj"], default="auto")
        s.add_argument("--groups", nargs="+", default=DEFAULT_GROUPS, choices=list(GROUPS))
        s.add_argument("--window", type=int, default=14); s.add_argument("--hidden", type=int, default=32)
        s.add_argument("--seeds", type=int, default=3); s.add_argument("--device", default="auto")
        s.add_argument("--cuts", nargs="+", default=CUTS); s.add_argument("--boot", type=int, default=1000)
        s.add_argument("--no-deep", action="store_true", help="ridge models only (no torch needed)")
        s.add_argument("--ablate", action="store_true", help="also leave out each driver group in turn")
        s.add_argument("--tag", default="", help="name part for the output files, e.g. wadj")
        if name == "run":
            s.add_argument("--index", default="WI_WBI")
        else:
            s.add_argument("--indices-list", nargs="+", default=TRUSTED)
    a = p.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
