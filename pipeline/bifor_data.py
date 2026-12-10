#!/usr/bin/env python3
"""BIFoR site data (weather, soil, leaf traits) joined to the camera results.

  python bifor_data.py ingest          --bifor-dir DIR --outdir OUT   weather + soil + traits -> tidy tables
  python bifor_data.py clock-check     --outdir OUT                   camera clock against the sun (UTC? DST jump?)
  python bifor_data.py transpiration   --outdir OUT                   canopy water uptake onset per array (soil)
  python bifor_data.py weather-adjust  --outdir OUT                   remove cloud and vapour noise from the indices
  python bifor_data.py thermal-time    --outdir OUT                   warmth (GDD) at onset, hindcast for 2021-2025
  python bifor_data.py stress          --outdir OUT                   index response to dry spells, per tile
  python bifor_data.py traits          --outdir OUT                   eCO2 vs aCO2 leaf traits (SLA, LMA, LAI)
  python bifor_data.py camera-contrast --outdir OUT                   eCO2 camera (246, A6) vs aCO2 camera (245, A5)
  python bifor_data.py dashboard       --outdir OUT                   JSON files for the dashboard (public/data)
  python bifor_data.py all             --bifor-dir DIR --outdir OUT   every step above in order

Inputs from the camera pipeline (in OUT, default .\\analysis-output): daily_summary.csv, indices_daily.csv (or indices_daily_adj.csv),
gp_onset_<index>.csv. Inputs from BIFoR (in DIR): the Requested-datasets folder as delivered.
Needs: numpy pandas scipy scikit-learn (odfpy is not needed).
All times are UTC. Site position is approximate (same values as the dense stage)."""
import argparse, json, sys, time
from pathlib import Path
import numpy as np, pandas as pd

LAT, LON = 52.80, -2.30
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "analysis-output"   # where run_all.ps1 puts the results
BASE = pd.Timestamp("2026-01-01")
TREAT = {"A1": "eCO2", "A4": "eCO2", "A6": "eCO2", "A2": "aCO2", "A3": "aCO2", "A5": "aCO2",
         "A7": "undist", "A8": "undist", "A9": "undist"}
FUMIGATION_FROM = 2017          # first growing season with CO2 enrichment (project proposal, section 2.3)
DEFAULT_MAP = ["245=A5", "246=A6"]     # camera to array, confirmed by the team on 9 December 2026
DST_2026 = pd.Timestamp("2026-03-29")   # UK clocks go forward on the last Sunday of March
MAIN = ["WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5",
        "NIRv", "kNDVI"]
META = {"camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx",
        "cy", "brightness", "elev_mean"}


def say(*a):
    print(*a, flush=True)


# --------------------------------------------------------------------------- sun and sky
def solar_elevation(ts, lat=LAT, lon=LON):
    """Solar elevation in degrees (NOAA approximation) for UTC timestamps; lon positive east.
    Same formula as intraday_ts.py so both stages agree."""
    ts = pd.DatetimeIndex(ts)
    doy = ts.dayofyear.to_numpy(float)
    hr = (ts.hour + ts.minute / 60 + ts.second / 3600).to_numpy(float)
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g)
                    - 0.040849 * np.sin(2 * g))
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
           + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    ha = np.radians((hr * 60 + eqt + 4 * lon) / 4 - 180)
    la = np.radians(lat)
    cz = np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha)
    return 90 - np.degrees(np.arccos(np.clip(cz, -1, 1)))


def solar_noon_h(days, lon=LON):
    """Solar noon in decimal UTC hours for each day (NOAA equation of time)."""
    doy = pd.DatetimeIndex(days).dayofyear.to_numpy(float)
    g = 2 * np.pi / 365 * (doy - 1)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g)
                    - 0.040849 * np.sin(2 * g))
    return (720 - 4 * lon - eqt) / 60


def clear_sky_par(elev_deg):
    """Clear-sky PAR (umol m-2 s-1): Haurwitz global irradiance times 2.02 umol per J of global light.
    Only the ratio observed/clear is used (clearness), so the constant matters little."""
    cz = np.sin(np.radians(np.asarray(elev_deg, float)))
    g = np.where(cz > 0.05, 1098 * cz * np.exp(-0.057 / np.clip(cz, 0.05, None)), np.nan)
    return g * 2.02


def day_length_h(days, lat=LAT):
    doy = pd.DatetimeIndex(days).dayofyear.to_numpy(float)
    dec = np.radians(23.44) * np.sin(2 * np.pi * (284 + doy) / 365)
    x = np.clip(-np.tan(np.radians(lat)) * np.tan(dec), -1, 1)
    return 2 * np.degrees(np.arccos(x)) / 15


# --------------------------------------------------------------------------- ingest
def read_weather(d):
    files = sorted((d / "weather_data").glob("FACE_weather_30min_*.csv"))
    if not files:
        sys.exit(f"no weather files in {d / 'weather_data'}")
    w = pd.concat([pd.read_csv(f, low_memory=False) for f in files], ignore_index=True)
    w["time"] = pd.to_datetime(w["time"], utc=True).dt.tz_convert(None)
    return w.sort_values("time").drop_duplicates("time").reset_index(drop=True)


def weather_tables(w):
    """30-min table with sun and sky terms, and a daily table of plant-relevant drivers."""
    w = w.copy()
    w["elev"] = solar_elevation(w["time"])
    w["par_clear"] = clear_sky_par(w["elev"])
    w["clearness"] = np.where(w["elev"] > 10, (w["PAR"] / w["par_clear"]).clip(0, 1.5), np.nan)
    w["vap"] = w["SVP"] - w["VPD"]                       # actual vapour pressure (kPa): water in the air column
    w["day"] = w["time"].dt.normalize()
    hr = w["time"].dt.hour
    win = w[(hr >= 10) & (hr < 14)]                    # same 10-14 UTC window the camera stage uses
    d = w.groupby("day").agg(T_mean=("air_temp", "mean"), T_min=("air_temp_min", "min"),
                             T_max=("air_temp_max", "max"), rain=("pcpn", "sum"), RH=("RH", "mean"),
                             VPD_mean=("VPD", "mean"), VPD_max=("VPD", "max"), WS=("WS", "mean"),
                             net_rad=("net_rad", "mean"),
                             PAR_sum=("PAR", lambda x: x.clip(lower=0).sum() * 1800 / 1e6))
    d = d.join(win.groupby("day").agg(clearness_win=("clearness", "mean"), vap_win=("vap", "mean"),
                                      VPD_win=("VPD", "mean"), T_win=("air_temp", "mean"),
                                      PAR_win=("PAR", "mean"))).reset_index()
    d["year"] = d["day"].dt.year
    d["gdd_inc"] = (d["T_mean"] - 5).clip(lower=0)                 # growing degree days, base 5 C
    d["gdd5"] = d.groupby("year")["gdd_inc"].cumsum()             # accumulated from 1 January
    season = np.where(d["day"].dt.month >= 11, d["year"] + 1, d["year"])   # chilling from 1 November
    d["chill_days"] = (d["T_mean"] < 5).astype(int).groupby(season).cumsum()
    d["photoperiod_h"] = day_length_h(d["day"])
    for k in (3, 7, 14):
        d[f"rain_{k}d"] = d["rain"].rolling(k, min_periods=1).sum()
    api, prev = [], 0.0
    for r in d["rain"].fillna(0).to_numpy():                         # antecedent precipitation index
        prev = 0.9 * prev + r; api.append(prev)
    d["api"] = api
    return w, d


def label_offset_min(w):
    """PAR-weighted centre of each day minus solar noon (minutes), median over days. About 0 means the 30-min
    labels mark the middle of each interval; about +15 the start; about -15 the end."""
    x = w[w["PAR"].notna()].copy()
    x["h"] = x["time"].dt.hour + x["time"].dt.minute / 60
    p = x["PAR"].clip(lower=0)
    cen = (x["h"] * p).groupby(x["day"]).sum() / p.groupby(x["day"]).sum()
    return float(((cen - solar_noon_h(cen.index)) * 60).median())


def read_soil(d):
    """Daily soil table: one row per day, array, sensor, depth. Also the day-time drawdown of soil moisture
    (06 UTC minus 18 UTC), the classic sign of root water uptake by a transpiring canopy."""
    out = []
    for f in sorted((d / "soil_data").glob("FACE_soil_30min_long_*.csv")):
        say(f"  soil: {f.name}")
        for c in pd.read_csv(f, usecols=["time", "array", "tree_ID", "sensor", "depth", "vwc", "temp", "EC"],
                             chunksize=1_500_000, low_memory=False):
            c["time"] = pd.to_datetime(c["time"], utc=True).dt.tz_convert(None)
            c["day"] = c["time"].dt.normalize(); c["h"] = c["time"].dt.hour
            c["v06"] = np.where(c["h"] == 6, c["vwc"], np.nan)
            c["v18"] = np.where(c["h"] == 18, c["vwc"], np.nan)
            g = c.groupby(["day", "array", "tree_ID", "sensor", "depth"]).agg(
                vwc_sum=("vwc", "sum"), vwc_n=("vwc", "count"), temp_sum=("temp", "sum"), temp_n=("temp", "count"),
                v06_sum=("v06", "sum"), v06_n=("v06", "count"), v18_sum=("v18", "sum"), v18_n=("v18", "count"))
            out.append(g)
    if not out:
        sys.exit(f"no soil files in {d / 'soil_data'}")
    g = pd.concat(out).groupby(level=[0, 1, 2, 3, 4]).sum()       # chunks may split a day
    for v in ("vwc", "temp", "v06", "v18"):
        g[v] = g[f"{v}_sum"] / g[f"{v}_n"].replace(0, np.nan)
    g["drawdown"] = g["v06"] - g["v18"]
    g = g[["vwc", "temp", "drawdown", "vwc_n"]].reset_index()
    s = g.groupby(["day", "array", "sensor", "depth"]).agg(vwc=("vwc", "mean"), temp=("temp", "mean"),
                                                        drawdown=("drawdown", "mean"),
                                                        n_locations=("tree_ID", "nunique")).reset_index()
    s["treatment"] = s["array"].map(TREAT)
    return s


def read_traits(d):
    t = {}
    sla = pd.read_csv(d / "SLA_LMA" / "SLA_summary_treat_by_year.csv")
    t["sla_treat_year"] = sla[["year", "treatment", "species", "SLA_mean", "SLA_sd", "SLA_med"]]
    t["lma_array"] = pd.read_csv(d / "SLA_LMA" / "LMA_summary_array_all_years.csv")
    t["lai_array_year"] = pd.read_csv(d / "LAI" / "LAI_LL_summary_by_year_array.csv")
    t["lai_treat_year"] = pd.read_csv(d / "LAI" / "LAI_LL_summary_by_year_treatment.csv")
    gl = pd.read_csv(d / "green_leaves" / "green_leaves.csv", low_memory=False)
    t["green_leaves_oak"] = gl[gl["species"] == "oak"][["year", "month", "date", "doy", "treatment", "array",
                                                         "canopy", "tree_ID", "SLA", "LMA", "N", "C", "C_N"]]
    return t


def cmd_ingest(a):
    src, out = Path(a.bifor_dir), Path(a.outdir)
    if not (src / "weather_data").exists() and (src / "Requested-datasets").exists():
        src = src / "Requested-datasets"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    w30, wd = weather_tables(read_weather(src))
    off = label_offset_min(w30)
    say(f"weather: {w30['time'].min()} to {w30['time'].max()}, {len(w30)} rows; "
        f"PAR centre minus solar noon = {off:+.1f} min (about 0 = labels mark interval middles)")
    w30.drop(columns=["day"]).to_csv(out / "drivers_30min.csv", index=False)
    wd.round(4).to_csv(out / "drivers_daily.csv", index=False)
    s = read_soil(src)
    s.round(4).to_csv(out / "soil_daily.csv", index=False)
    say(f"soil: {s['day'].min().date()} to {s['day'].max().date()}, arrays {sorted(s['array'].unique())}, "
        f"{len(s)} daily rows")
    # site-level soil series for the camera models: mean over the FACE arrays (A1-A6) of the WET150 probes
    site = (s[(s["sensor"] == "WET150") & s["array"].isin(["A1", "A2", "A3", "A4", "A5", "A6"])]
            .groupby(["day", "depth"])[["vwc", "temp", "drawdown"]].mean().unstack("depth"))
    site.columns = [f"soil_{v}_{int(round(dep * 100))}cm" for v, dep in site.columns]
    site.reset_index().round(4).to_csv(out / "soil_site_daily.csv", index=False)
    for k, v in read_traits(src).items():
        v.to_csv(out / f"traits_{k}.csv", index=False)
    (out / "bifor_ingest_info.json").write_text(json.dumps({
        "source": str(src), "weather_from": str(w30["time"].min()), "weather_to": str(w30["time"].max()),
        "soil_from": str(s["day"].min().date()), "soil_to": str(s["day"].max().date()),
        "par_label_offset_min": round(off, 1), "seconds": round(time.time() - t0, 1)}, indent=1))
    say(f"ingest done in {time.time() - t0:.0f} s -> {out}")


# --------------------------------------------------------------------------- clock check
def clock_table(ds):
    """ds: daily_summary.csv with first_light_h / last_light_h. The middle of the camera's light window should sit
    on solar noon if the camera clock is UTC; a 60-min jump at the end of March would mean local time."""
    ds = ds.copy()
    ds["day"] = pd.to_datetime(ds["day"])
    ds["mid_h"] = (ds["first_light_h"] + ds["last_light_h"]) / 2
    ds["solar_noon_h"] = solar_noon_h(ds["day"])
    ds["offset_min"] = (ds["mid_h"] - ds["solar_noon_h"]) * 60
    return ds[["camera", "day", "first_light_h", "last_light_h", "mid_h", "solar_noon_h", "offset_min"]]


def clock_verdict(t, tol=15.0):
    rows = []
    for cam, g in t.groupby("camera"):
        b = g[g["day"] < DST_2026]["offset_min"].median(); af = g[g["day"] >= DST_2026]["offset_min"].median()
        md = g["offset_min"].median()
        ok = abs(md) < tol and abs(af - b) < tol
        rows.append({"camera": str(cam), "days": len(g), "median_offset_min": round(md, 1),
                     "before_29_march_min": round(b, 1), "after_29_march_min": round(af, 1),
                     "jump_min": round(af - b, 1),
                     "verdict": "UTC, no daylight-saving jump" if ok else "CHECK: offset or jump found"})
    return pd.DataFrame(rows)


def cmd_clock(a):
    out = Path(a.outdir)
    ds = pd.read_csv(a.daily_summary or out / "daily_summary.csv", dtype={"camera": str})
    t = clock_table(ds.dropna(subset=["first_light_h", "last_light_h"]))
    v = clock_verdict(t)
    t.round(3).to_csv(out / "clock_check_days.csv", index=False); v.to_csv(out / "clock_check.csv", index=False)
    say(v.to_string(index=False))


# --------------------------------------------------------------------------- transpiration onset (soil)
def hinge_fit(t, y, lo=None, hi=None):
    """y = a + b * max(0, t - t0): grid search over t0 in [lo, hi] (default: 10th to 90th percentile of t).
    Returns t0, a, b, residual sd."""
    best = None
    lo = np.percentile(t, 10) if lo is None else lo
    hi = np.percentile(t, 90) if hi is None else hi
    for t0 in np.arange(lo, hi + 1):
        X = np.c_[np.ones_like(t), np.clip(t - t0, 0, None)]
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        sse = float(((y - X @ coef) ** 2).sum())
        if best is None or sse < best[0]:
            best = (sse, t0, coef)
    sse, t0, (c0, c1) = best
    return t0, c0, c1, np.sqrt(sse / max(len(t) - 3, 1))


def transpiration_onsets(soil, drivers, start="03-01", end="06-10", search=("04-01", "05-31"), n_boot=300, seed=0):
    """For each year, array and probe depth: the day the dry-day soil drawdown starts to rise (hinge model on
    days with less than 0.2 mm rain), with a residual-bootstrap 90% interval. The break is searched only between
    1 April and 31 May (oak leaf-out at this latitude); a break on the edge of that window is flagged, because
    then the rise began earlier or later and the date is not trustworthy. Caveat: probe readings drift a little
    with soil temperature, so the 20 cm probe, whose daily temperature swing is small, is the headline."""
    rain = drivers.set_index("day")["rain"]
    rng = np.random.default_rng(seed)
    rows = []
    soil = soil[soil["drawdown"].notna()].copy()
    soil["year"] = soil["day"].dt.year
    for (yr, arr, sen, dep), g in soil.groupby(["year", "array", "sensor", "depth"]):
        g = g[(g["day"] >= f"{yr}-{start}") & (g["day"] <= f"{yr}-{end}")]
        g = g[g["day"].map(rain).fillna(99) < 0.2]
        if len(g) < 30 or g["day"].dt.month.max() < 5:
            continue
        t = g["day"].dt.dayofyear.to_numpy(float); y = g["drawdown"].to_numpy(float)
        lo = pd.Timestamp(f"{yr}-{search[0]}").dayofyear; hi = pd.Timestamp(f"{yr}-{search[1]}").dayofyear
        t0, c0, c1, sd = hinge_fit(t, y, lo, hi)
        fit = c0 + c1 * np.clip(t - t0, 0, None); res = y - fit
        boots = [hinge_fit(t, fit + rng.choice(res, len(res)), lo, hi)[0] for _ in range(n_boot)]
        b5, b95 = np.percentile(boots, [5, 95])
        day = lambda v: (pd.Timestamp(f"{yr}-01-01") + pd.Timedelta(days=float(v) - 1)).date()
        rows.append({"year": yr, "array": arr, "treatment": TREAT.get(arr, ""), "sensor": sen, "depth_m": dep,
                     "dry_days": len(g), "onset": day(t0), "onset_5pct": day(b5), "onset_95pct": day(b95),
                     "onset_doy": int(t0), "slope_per_day": round(float(c1), 5),
                     "rises": bool(c1 > 0), "at_edge": bool(t0 <= lo + 2 or t0 >= hi - 2)})
    return pd.DataFrame(rows)


def cmd_transpiration(a):
    out = Path(a.outdir)
    soil = pd.read_csv(out / "soil_daily.csv", parse_dates=["day"])
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    r = transpiration_onsets(soil, drv, n_boot=a.boot)
    r.to_csv(out / "transpiration_onset.csv", index=False)
    k = r[(r["sensor"] == "WET150") & (r["depth_m"] == 0.2) & r["rises"] & ~r["at_edge"]]
    say(k[["year", "array", "treatment", "onset", "onset_5pct", "onset_95pct", "slope_per_day"]]
        .to_string(index=False))
    say("by treatment (median onset day of year):")
    say(k.groupby(["year", "treatment"])["onset_doy"].median().unstack().to_string())


# --------------------------------------------------------------------------- weather adjustment of the indices
def index_columns(df):
    return [c for c in df.columns if c not in META and not c.endswith(("_sd", "_raw"))
            and pd.api.types.is_numeric_dtype(df[c])]


def weather_adjust(d, drv, cols, trend_days=15, covars=("clearness_win", "vap_win")):
    """Tile-level: residual = value minus a centred rolling median (the season). The residual is regressed on the
    day's sky terms, pooled over the camera's tiles; the fitted weather part is removed from the value. The season
    itself is untouched, so onset dates can only move through less noise, not through the regression.
    Returns the adjusted table and a summary with in-sample and leave-one-week-out R2."""
    d = d.merge(drv[["day", *covars]], on="day", how="left")
    adj, rows = d.copy(), []
    for cam, g in d.groupby("camera"):
        Z = g[list(covars)]
        zc = (Z - Z.mean()) / Z.std()
        ok_day = zc.notna().all(axis=1)
        week = g["day"].dt.isocalendar().week.to_numpy()
        for c in cols:
            y = g[c].astype(float)
            trend = y.groupby(g["roi_id"]).transform(
                lambda s: s.rolling(trend_days, center=True, min_periods=trend_days // 2).median())
            r = y - trend
            m = (ok_day & r.notna()).to_numpy()
            if m.sum() < 200:
                continue
            X = np.c_[np.ones(m.sum()), zc[m].to_numpy()]
            coef, *_ = np.linalg.lstsq(X, r[m].to_numpy(), rcond=None)
            r2 = 1 - ((r[m] - X @ coef) ** 2).sum() / ((r[m] - r[m].mean()) ** 2).sum()
            pred_cv = np.full(m.sum(), np.nan); wk = week[m]
            for k in np.unique(wk):                                  # leave one ISO week out
                tr = wk != k
                cf, *_ = np.linalg.lstsq(X[tr], r[m].to_numpy()[tr], rcond=None)
                pred_cv[~tr] = X[~tr] @ cf
            r2cv = 1 - ((r[m] - pred_cv) ** 2).sum() / ((r[m] - r[m].mean()) ** 2).sum()
            part = pd.Series(0.0, index=g.index)
            part[ok_day] = zc[ok_day].to_numpy() @ coef[1:]
            new = y - part
            dn = lambda s: s.groupby(g["roi_id"]).diff().std()
            rows.append({"camera": cam, "index": c, "r2_in_sample": round(float(r2), 3),
                         "r2_week_out": round(float(r2cv), 3),
                         **{f"coef_{v}": round(float(b), 5) for v, b in zip(covars, coef[1:])},
                         "day_to_day_noise_raw": round(float(dn(y)), 5),
                         "day_to_day_noise_adj": round(float(dn(new)), 5),
                         "noise_reduction_pct": round(float(100 * (1 - dn(new) / dn(y))), 1)})
            adj.loc[g.index, c] = new
            adj.loc[g.index, f"{c}_wx"] = part
    return adj.drop(columns=list(covars)), pd.DataFrame(rows)


def pick_indices(out, explicit=None):
    if explicit:
        return Path(explicit)
    adj = out / "indices_daily_adj.csv"
    return adj if adj.exists() else out / "indices_daily.csv"


def cmd_weather_adjust(a):
    out = Path(a.outdir)
    src = pick_indices(out, a.indices)
    say(f"input: {src.name}")
    d = pd.read_csv(src, dtype={"camera": str}, parse_dates=["day"], low_memory=False)
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    cols = [c for c in (a.indices_list or index_columns(d)) if c in d.columns]
    adj, summ = weather_adjust(d, drv, cols)
    adj.to_csv(out / "indices_daily_wadj.csv", index=False)
    summ.to_csv(out / "weather_adjust_summary.csv", index=False)
    say(summ[summ["index"].isin(MAIN)].to_string(index=False))
    say(f"-> indices_daily_wadj.csv (use with: ts_models.py gp {out / 'indices_daily_wadj.csv'} --index WI_WBI)")


# --------------------------------------------------------------------------- thermal time
def gdd_on(drv, day):
    r = drv.loc[drv["day"] == pd.Timestamp(day), "gdd5"]
    return float(r.iloc[0]) if len(r) else np.nan


def hindcast(drv, gdd):
    """First day in each year on which accumulated warmth reaches gdd."""
    res = {}
    for y, g in drv.groupby("year"):
        hit = g[g["gdd5"] >= gdd]["day"]
        res[int(y)] = hit.min().date() if len(hit) else None
    return res


def cmd_thermal(a):
    out = Path(a.outdir)
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    onsets = []
    for s in a.onsets or []:
        k, v = s.split("=", 1)
        onsets.append({"source": f"given {k}", "date": v})
    for f in sorted(out.glob("gp_onset_*.csv")):
        for r in pd.read_csv(f, dtype={"camera": str}).itertuples():
            if isinstance(r.onset_median, str):
                tag = "weather-adjusted " if "wadj" in f.stem else ""
                onsets.append({"source": f"GP {tag}{r.index} camera {r.camera}", "date": r.onset_median,
                               "lo": r.onset_5pct, "hi": r.onset_95pct})
    tp = out / "transpiration_onset.csv"
    if tp.exists():
        t = pd.read_csv(tp)
        t = t[(t["year"] == 2026) & (t["sensor"] == "WET150") & (t["depth_m"] == 0.2) & t["rises"] & ~t["at_edge"]]
        for r in t.itertuples():
            onsets.append({"source": f"soil drawdown {r.array}", "date": r.onset, "lo": r.onset_5pct,
                           "hi": r.onset_95pct})
    if not onsets:
        sys.exit("no onset dates: pass --onsets 245=2026-05-07 or run ts_models.py gp first")
    rows = []
    for o in onsets:
        g = gdd_on(drv, o["date"])
        row = {"source": o["source"], "onset": o["date"], "gdd5_at_onset": round(g, 1),
               "gdd5_lo": round(gdd_on(drv, o["lo"]), 1) if o.get("lo") else np.nan,
               "gdd5_hi": round(gdd_on(drv, o["hi"]), 1) if o.get("hi") else np.nan}
        row.update({f"same_warmth_{y}": d for y, d in hindcast(drv, g).items()})
        rows.append(row)
    r = pd.DataFrame(rows)
    r.to_csv(out / "thermal_time.csv", index=False)
    say(r.to_string(index=False))
    spring = (drv[drv["day"].dt.month.isin([3, 4])].groupby("year")
              .agg(T_mar_apr=("T_mean", "mean"), rain_mar_apr=("rain", "sum")).round(2))
    spring["gdd5_30_april"] = [round(gdd_on(drv, f"{y}-04-30"), 1) for y in spring.index]
    spring.to_csv(out / "spring_by_year.csv")
    say(spring.to_string())


# --------------------------------------------------------------------------- stress (dry spells)
def dry_spells(site, drv, depth_col="soil_vwc_20cm", drop=2.0, days=7, max_rain=5.0):
    """Windows where site soil moisture fell by at least `drop` (percentage points) over `days` days with less
    than `max_rain` mm of rain. Consecutive hits are merged into one spell."""
    x = site[["day", depth_col]].merge(drv[["day", "rain"]], on="day").sort_values("day").reset_index(drop=True)
    x["fall"] = x[depth_col].shift(days) - x[depth_col]
    x["rain_w"] = x["rain"].rolling(days, min_periods=1).sum()
    hit = (x["fall"] >= drop) & (x["rain_w"] < max_rain)
    spells, cur = [], None
    for dday, h in zip(x["day"], hit):
        if h and cur is None:
            cur = [dday - pd.Timedelta(days=days), dday]
        elif h:
            cur[1] = dday
        elif cur is not None:
            spells.append(tuple(cur)); cur = None
    if cur is not None:
        spells.append(tuple(cur))
    return spells


def spell_response(d, col, s0, s1, pre=14, n_boot=500, seed=0):
    """Per tile: mean value during the spell minus a straight line fitted to the `pre` days before it and carried
    forward (what the season alone would have given). Bootstrap over tiles for the camera mean."""
    rng = np.random.default_rng(seed); rows = []
    for (cam, roi), g in d.groupby(["camera", "roi_id"]):
        b = g[(g["day"] >= s0 - pd.Timedelta(days=pre)) & (g["day"] < s0)].dropna(subset=[col])
        w = g[(g["day"] >= s0) & (g["day"] <= s1)].dropna(subset=[col])
        if len(b) < pre // 2 or len(w) < 3:
            continue
        tb = (b["day"] - s0).dt.days.to_numpy(float); tw = (w["day"] - s0).dt.days.to_numpy(float)
        k = np.polyfit(tb, b[col].to_numpy(float), 1)
        resid = b[col].to_numpy(float) - np.polyval(k, tb)
        dev = float((w[col].to_numpy(float) - np.polyval(k, tw)).mean())
        rows.append({"camera": cam, "roi_id": roi, "anomaly": dev, "z": dev / (resid.std() + 1e-12),
                     "cx": g["cx"].iloc[0] if "cx" in g else np.nan, "cy": g["cy"].iloc[0] if "cy" in g else np.nan})
    t = pd.DataFrame(rows)
    summ = []
    for cam, g in t.groupby("camera"):
        v = g["anomaly"].to_numpy()
        bs = [rng.choice(v, len(v)).mean() for _ in range(n_boot)]
        summ.append({"camera": cam, "index": col, "tiles": len(v), "mean_anomaly": round(float(v.mean()), 5),
                     "ci5": round(float(np.percentile(bs, 5)), 5), "ci95": round(float(np.percentile(bs, 95)), 5),
                     "share_tiles_below": round(float((v < 0).mean()), 3),
                     "median_z": round(float(np.median(g["z"])), 2)})
    return t, pd.DataFrame(summ)


def lagged_links(d, drv, site, cols, max_lag=7):
    """Spearman correlation between day-to-day changes of the camera-median index and drivers, at lags 0..max_lag
    (driver leads). First differences remove the shared seasonal rise."""
    from scipy.stats import spearmanr
    z = drv[["day", "VPD_max", "rain", "T_mean", "clearness_win"]].merge(site, on="day", how="left")
    rows = []
    for cam, g in d.groupby("camera"):
        m = g.groupby("day")[cols].median().reset_index().merge(z, on="day").sort_values("day")
        for c in cols:
            dy = m[c].diff()
            for v in ("VPD_max", "rain", "T_mean", "soil_vwc_20cm", "soil_drawdown_20cm"):
                if v not in m:
                    continue
                dv = m[v].diff() if v.startswith("soil_vwc") else m[v]
                for L in range(max_lag + 1):
                    ok = dy.notna() & dv.shift(L).notna()
                    if ok.sum() < 30:
                        continue
                    rho, p = spearmanr(dy[ok], dv.shift(L)[ok])
                    rows.append({"camera": cam, "index": c, "driver": v, "lag_days": L, "rho": round(float(rho), 3),
                                 "p": float(p), "n": int(ok.sum())})
    r = pd.DataFrame(rows)
    if len(r):   # Benjamini-Hochberg over all tests
        p = r["p"].to_numpy(); o = np.argsort(p); q = p[o] * len(p) / np.arange(1, len(p) + 1)
        q = np.minimum.accumulate(q[::-1])[::-1]; r.loc[r.index[o], "q_bh"] = np.clip(q, 0, 1)
    return r


def cmd_stress(a):
    out = Path(a.outdir)
    src = out / "indices_daily_wadj.csv"
    src = src if src.exists() else pick_indices(out)
    say(f"input: {src.name}")
    d = pd.read_csv(src, dtype={"camera": str}, parse_dates=["day"], low_memory=False)
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    site = pd.read_csv(out / "soil_site_daily.csv", parse_dates=["day"])
    cols = [c for c in (a.indices_list or MAIN) if c in d.columns]
    last = d["day"].max()
    first = max(d["day"].min(), pd.Timestamp(a.leaf_from))          # spells before leaf-out say nothing about leaves
    spells = [(max(s0, first), s1) for s0, s1 in dry_spells(site, drv, drop=a.drop) if s0 <= last and s1 >= first]
    say("dry spells in the camera period: " + (", ".join(f"{s0.date()} to {min(s1, last).date()}"
                                                       for s0, s1 in spells) or "none"))
    tiles, summ = [], []
    for s0, s1 in spells:
        for c in cols:
            t, s = spell_response(d, c, s0, min(s1, last))
            t["index"] = c; t["spell_start"] = s0.date(); s["spell_start"] = s0.date()
            tiles.append(t); summ.append(s)
    if summ:
        pd.concat(tiles).to_csv(out / "stress_tiles.csv", index=False)
        S = pd.concat(summ); S.to_csv(out / "stress_spells.csv", index=False); say(S.to_string(index=False))
    links = lagged_links(d, drv, site, cols)
    links.to_csv(out / "stress_links.csv", index=False)
    top = links[links["q_bh"] < 0.05].sort_values("q_bh").head(25) if len(links) else links
    say("driver links that survive the false-discovery correction (q < 0.05):")
    say(top.to_string(index=False) if len(top) else "  none")


# --------------------------------------------------------------------------- leaf traits (ground truth)
def paired_years(tab, value, label, n_boot=2000, seed=0, a="eCO2", b="aCO2"):
    p = tab.pivot_table(index="year", columns="treatment", values=value)
    p = p[p.index >= FUMIGATION_FROM].dropna(subset=[a, b])
    dif = (p[a] - p[b]).to_numpy()
    rng = np.random.default_rng(seed)
    bs = [rng.choice(dif, len(dif)).mean() for _ in range(n_boot)]
    from scipy.stats import wilcoxon
    pw = float(wilcoxon(dif).pvalue) if len(dif) >= 5 else np.nan
    return {"trait": label, "comparison": f"{a} minus {b}", "years": f"{p.index.min()}-{p.index.max()}",
            "n_years": len(dif), "mean_a": round(float(p[a].mean()), 3), "mean_b": round(float(p[b].mean()), 3),
            "mean_difference": round(float(dif.mean()), 3), "ci5": round(float(np.percentile(bs, 5)), 3),
            "ci95": round(float(np.percentile(bs, 95)), 3),
            "pct_of_b": round(float(100 * (p[a].mean() / p[b].mean() - 1)), 1),
            "years_lower": int((dif < 0).sum()), "wilcoxon_p": round(pw, 4) if pw == pw else None}


def cmd_traits(a):
    out = Path(a.outdir)
    sla = pd.read_csv(out / "traits_sla_treat_year.csv")
    lai = pd.read_csv(out / "traits_lai_treat_year.csv")
    lma = pd.read_csv(out / "traits_lma_array.csv")
    rows = [paired_years(sla[sla["species"] == "oak"], "SLA_mean", "oak SLA (m2/kg), July-August"),
            paired_years(lai[lai["species"] == "oak"], "mean", "oak LAI from litter (m2/m2)"),
            paired_years(sla[sla["species"] == "oak"], "SLA_mean", "oak SLA (infrastructure check)",
                         a="undist", b="aCO2")]
    r = pd.DataFrame(rows); r.to_csv(out / "traits_effects.csv", index=False); say(r.to_string(index=False))
    o = lma[lma["species"] == "oak"][["treatment", "array", "LMA_mean", "LMA_sd"]].sort_values(["treatment", "array"])
    o.to_csv(out / "traits_lma_oak_by_array.csv", index=False)
    say("\noak LMA (g/m2) by array, all years pooled:"); say(o.to_string(index=False))


# --------------------------------------------------------------------------- camera contrast (needs mapping)
def baci(d, col, cam_t, cam_c, before_end, after_start, after_end, block=7, n_boot=2000, seed=0):
    """Difference between the two cameras (treatment minus control) after leaf-out minus the same difference
    before leaf-out. Weekly block bootstrap for the interval. One array per group: a description, not a test."""
    m = d.groupby(["day", "camera"])[col].median().unstack()
    if cam_t not in m or cam_c not in m:
        return None
    D = (m[cam_t] - m[cam_c]).dropna()
    b = D[D.index < before_end]; af = D[(D.index >= after_start) & (D.index <= after_end)]
    if len(b) < 14 or len(af) < 7:
        return None
    rng = np.random.default_rng(seed)
    def boot(s):
        blocks = [s.iloc[i:i + block].to_numpy() for i in range(0, len(s), block)]
        return np.concatenate([blocks[j] for j in rng.integers(0, len(blocks), len(blocks))]).mean()
    bs = [boot(af) - boot(b) for _ in range(n_boot)]
    return {"index": col, "before_mean": round(float(b.mean()), 5), "before_sd": round(float(b.std()), 6),
            "after_mean": round(float(af.mean()), 5),
            "effect": round(float(af.mean() - b.mean()), 5), "ci5": round(float(np.percentile(bs, 5)), 5),
            "ci95": round(float(np.percentile(bs, 95)), 5),
            "effect_in_before_sd": round(float((af.mean() - b.mean()) / (b.std() + 1e-12)), 2)}


def cmd_contrast(a):
    out = Path(a.outdir)
    mp = dict(s.split("=", 1) for s in (a.map or []))
    if len(mp) != 2:
        say("camera-contrast needs the array of each camera, for example: --map 245=A5 246=A6")
        return
    tr = {cam: TREAT.get(arr) for cam, arr in mp.items()}
    cam_t = [c for c, t in tr.items() if t == "eCO2"]; cam_c = [c for c, t in tr.items() if t != "eCO2"]
    if len(cam_t) != 1 or len(cam_c) != 1:
        sys.exit(f"need one eCO2 camera and one control camera, got {tr}")
    src = out / "indices_daily_wadj.csv"
    src = src if src.exists() else pick_indices(out)
    d = pd.read_csv(src, dtype={"camera": str}, parse_dates=["day"], low_memory=False)
    rows = [r for c in (a.indices_list or MAIN) if c in d
            for r in [baci(d, c, cam_t[0], cam_c[0], pd.Timestamp(a.before_end), pd.Timestamp(a.after_start),
                           d["day"].max())] if r]
    r = pd.DataFrame(rows); r.insert(0, "contrast", f"{cam_t[0]} ({mp[cam_t[0]]}) minus {cam_c[0]} ({mp[cam_c[0]]})")
    soil = pd.read_csv(out / "soil_daily.csv", parse_dates=["day"])
    s = soil[(soil["sensor"] == "WET150") & (soil["depth"] == 0.2) & soil["array"].isin(mp.values())]
    sv = s.pivot_table(index="day", columns="array", values="vwc")
    if set(mp.values()) <= set(sv.columns):
        ds = sv[mp[cam_t[0]]] - sv[mp[cam_c[0]]]
        r["soil_vwc20_diff_before"] = round(float(ds[ds.index < a.before_end].mean()), 2)
        r["soil_vwc20_diff_after"] = round(float(ds[ds.index >= a.after_start].mean()), 2)
    r.to_csv(out / "camera_contrast.csv", index=False); say(r.to_string(index=False))
    say("Note: one array per group. Camera position, view angle and tree mix differ too, so this is a description.")


# --------------------------------------------------------------------------- dashboard export
def wrap(source, note, data):
    return {"provenance": "result", "source": source, "note": note,
            "generated": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%MZ"), "data": data}


RESTRICTED_NOTE = ("BIFoR marks the soil, LAI, SLA/LMA and green-leaf data 'Open within the BIFoR team' (weather is "
                   "'Open'). The team chose to show results built on them; --weather-only leaves them out.")
TRUSTED_IDX = MAIN


def _records(df, nd=5):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
        elif pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].round(nd)
    return json.loads(df.to_json(orient="records"))


def _series(s, nd=5):
    return [None if (v is None or v != v) else round(float(v), nd) for v in s]


def _camera_medians(path, cols):
    d = pd.read_csv(path, dtype={"camera": str}, parse_dates=["day"], usecols=lambda c: c in {"camera", "day", *cols},
                    low_memory=False)
    return d.groupby(["camera", "day"])[[c for c in cols if c in d]].median()


def export_site(out, weather_only):
    """site.json: daily weather (and soil) for the camera period, warmth by year, spring summary, clock check."""
    drv = pd.read_csv(out / "drivers_daily.csv", parse_dates=["day"])
    x = drv[(drv["day"] >= "2026-01-01") & (drv["day"] <= "2026-06-30")].copy()
    cols = ["T_mean", "T_min", "T_max", "rain", "VPD_max", "VPD_mean", "PAR_sum", "clearness_win", "vap_win", "gdd5",
            "photoperiod_h", "RH"]
    data = {"days": x["day"].dt.strftime("%Y-%m-%d").tolist(), "weather": {c: _series(x[c], 3) for c in cols if c in x}}
    g = drv[drv["day"].dt.month <= 7]
    data["gdd_by_year"] = {str(y): _series(gg.sort_values("day")["gdd5"], 1) for y, gg in g.groupby("year")}
    if (out / "spring_by_year.csv").exists():
        data["spring"] = _records(pd.read_csv(out / "spring_by_year.csv"), 2)
    if (out / "clock_check.csv").exists():
        data["clock"] = _records(pd.read_csv(out / "clock_check.csv", dtype={"camera": str}), 2)
    if (out / "clock_check_days.csv").exists():
        c = pd.read_csv(out / "clock_check_days.csv", dtype={"camera": str})
        data["clock_days"] = {cam: {"days": g2["day"].tolist(), "offset_min": _series(g2["offset_min"], 1)}
                              for cam, g2 in c.groupby("camera")}
    if (out / "bifor_ingest_info.json").exists():
        data["ingest"] = json.loads((out / "bifor_ingest_info.json").read_text())
    if not weather_only and (out / "soil_daily.csv").exists():
        s = pd.read_csv(out / "soil_daily.csv", parse_dates=["day"])
        s = s[(s["sensor"] == "WET150") & (s["day"] >= "2026-01-01") & (s["day"] <= "2026-06-30")]
        days = pd.DatetimeIndex(pd.to_datetime(data["days"]))
        soil = {}
        for (arr, dep), gg in s.groupby(["array", "depth"]):
            gg = gg.set_index("day").reindex(days)
            soil.setdefault(arr, {})[f"{int(round(dep * 100))}cm"] = {"vwc": _series(gg["vwc"], 2),
                                                                     "drawdown": _series(gg["drawdown"], 3)}
        data["soil"] = soil
        data["treatment"] = {a: TREAT.get(a, "") for a in soil}
    return wrap("drivers_daily.csv, soil_daily.csv, clock_check.csv", "BIFoR site weather (UTC days) and FACE-array "
                "soil probes (WET150; two locations per array, averaged).", data)


def export_wadj(out):
    if not (out / "weather_adjust_summary.csv").exists():
        return None
    summ = pd.read_csv(out / "weather_adjust_summary.csv", dtype={"camera": str})
    data = {"summary": _records(summ, 4)}
    raw = pick_indices(out); adj = out / "indices_daily_wadj.csv"
    if raw.exists() and adj.exists():
        cols = [c for c in TRUSTED_IDX if c in summ["index"].unique()]
        r, w = _camera_medians(raw, cols), _camera_medians(adj, cols)
        series = {}
        for cam in sorted(r.index.get_level_values(0).unique()):
            rr, ww = r.loc[cam], w.loc[cam]
            series[cam] = {"days": [d.strftime("%Y-%m-%d") for d in rr.index],
                           "raw": {c: _series(rr[c]) for c in cols}, "adj": {c: _series(ww[c].reindex(rr.index)) for c in cols}}
        data["series"] = series; data["raw_source"] = raw.name
    on = []
    for f in sorted(out.glob("gp_onset_*.csv")):
        t = pd.read_csv(f, dtype={"camera": str})
        t["table"] = "weather-adjusted" if "wadj" in f.stem else "before weather adjustment"
        on.append(t)
    if on:
        data["onsets"] = _records(pd.concat(on))
    return wrap("weather_adjust_summary.csv, indices_daily_wadj.csv, gp_onset_*.csv",
                "Season kept as a 15-day rolling median per tile; day-to-day residuals regressed on clearness and air "
                "vapour (10-14 UTC); R2 checked on held-out ISO weeks.", data)


def export_onset(out, weather_only):
    data = {}
    if (out / "thermal_time.csv").exists():
        t = pd.read_csv(out / "thermal_time.csv")
        if weather_only:
            t = t[~t["source"].str.startswith("soil")]
        data["thermal"] = _records(t, 1)
    if not weather_only and (out / "transpiration_onset.csv").exists():
        data["transpiration"] = _records(pd.read_csv(out / "transpiration_onset.csv"))
    return wrap("thermal_time.csv, transpiration_onset.csv", "Warmth = growing degree days above 5 C from 1 January. "
                "Water-use onset = start of the rise in dry-day soil drawdown (06 to 18 UTC), hinge model, 90% "
                "bootstrap interval; searched 1 April to 31 May.", data) if data else None


def export_stress(out):
    if not (out / "stress_spells.csv").exists():
        return None
    data = {"spells": _records(pd.read_csv(out / "stress_spells.csv", dtype={"camera": str}))}
    if (out / "stress_tiles.csv").exists():
        t = pd.read_csv(out / "stress_tiles.csv", dtype={"camera": str})
        data["tiles"] = {f"{cam}|{idx}": {"ids": g["roi_id"].astype(int).tolist(), "anomaly": _series(g["anomaly"]),
                                          "z": _series(g["z"], 2)}
                         for (cam, idx), g in t.groupby(["camera", "index"])}
    if (out / "stress_links.csv").exists():
        l = pd.read_csv(out / "stress_links.csv", dtype={"camera": str})
        data["links_tested"] = int(len(l))
        data["links"] = _records(l.sort_values("q_bh").head(60), 4)
    return wrap("stress_spells.csv, stress_tiles.csv, stress_links.csv", "Dry spell: site soil moisture at 20 cm fell "
                "by 2 points or more over 7 days with under 5 mm of rain. Tile anomaly = mean during the spell minus a "
                "straight line fitted to the 14 days before it.", data)


def export_traits(out):
    if not (out / "traits_effects.csv").exists():
        return None
    sla = pd.read_csv(out / "traits_sla_treat_year.csv"); lai = pd.read_csv(out / "traits_lai_treat_year.csv")
    data = {"effects": _records(pd.read_csv(out / "traits_effects.csv"), 4),
            "sla_by_year": _records(sla[sla["species"] == "oak"][["year", "treatment", "SLA_mean", "SLA_sd"]], 3),
            "lai_by_year": _records(lai[lai["species"] == "oak"][["year", "treatment", "mean", "sd"]]
                                    if "sd" in lai else lai[lai["species"] == "oak"][["year", "treatment", "mean"]], 3),
            "fumigation_from": FUMIGATION_FROM}
    if (out / "traits_lma_oak_by_array.csv").exists():
        data["lma_by_array"] = _records(pd.read_csv(out / "traits_lma_oak_by_array.csv"), 2)
    return wrap("traits_*.csv (BIFoR SLA_LMA and LAI deliveries)", "Oak leaves sampled in July and August. eCO2 arrays: "
                "A1, A4, A6; aCO2: A2, A3, A5; undisturbed: A7, A8, A9. Paired by year from 2017.", data)


def export_contrast(out, mp):
    if not (out / "camera_contrast.csv").exists():
        return None
    data = {"rows": _records(pd.read_csv(out / "camera_contrast.csv"), 5), "map": mp}
    src = out / "indices_daily_wadj.csv"
    src = src if src.exists() else pick_indices(out)
    if src.exists() and len(mp) == 2:
        cols = [c for c in TRUSTED_IDX]
        m = _camera_medians(src, cols)
        t = [c for c, arr in mp.items() if TREAT.get(arr) == "eCO2"][0]; c0 = [c for c in mp if c != t][0]
        a, b = m.loc[t], m.loc[c0]
        idx = a.index.intersection(b.index)
        data["diff"] = {"days": [d.strftime("%Y-%m-%d") for d in idx],
                        "values": {k: _series((a.loc[idx, k] - b.loc[idx, k])) for k in cols if k in a}}
        data["source_table"] = src.name
    return wrap("camera_contrast.csv", "Daily camera medians: eCO2 camera minus aCO2 camera. Before = up to 31 March "
                "(no leaves), after = 15 May on. Weekly block bootstrap. One array per group, so a description.", data)


def export_multimodal(out):
    data, srcs = {}, []
    for tag, label in (("", "auto"), ("_wadj", "wadj")):
        r, g = out / f"multimodal{tag}_results_all.csv", out / f"multimodal{tag}_gain_all.csv"
        if r.exists():
            rr = pd.read_csv(r, dtype={"camera": str}).fillna({"dropped_group": ""})
            rr = rr[["index", "dropped_group", "camera", "cut", "model", "h", "rmse", "skill_vs_persistence"]]
            data[label] = {"results": _records(rr, 4),
                           "gain": _records(pd.read_csv(g, dtype={"camera": str}).fillna({"dropped_group": ""}), 4)
                           if g.exists() else []}
            srcs.append(r.name)
            info = sorted(out.glob(f"multimodal{tag}_run_info_*.json"))
            if info:
                data[label]["info"] = json.loads(info[0].read_text())
    return wrap(", ".join(srcs), "Rolling-origin forecasts from 10 Apr, 22 Apr, 4 May and 14 May; horizons 1, 7 and 14 "
                "days; skill against 'tomorrow = today'. Gains are against ridge_ar_tuned with a bootstrap over "
                "forecast days.", data) if data else None


def cmd_dashboard(a):
    out, site = Path(a.outdir), Path(a.site_dir)
    site.mkdir(parents=True, exist_ok=True)
    wo = a.weather_only
    mp = dict(s.split("=", 1) for s in (a.map or []))
    files = {"bifor_site.json": export_site(out, wo), "bifor_wadj.json": export_wadj(out),
             "bifor_onset.json": export_onset(out, wo), "bifor_multimodal.json": export_multimodal(out)}
    if not wo:
        files.update({"bifor_stress.json": export_stress(out), "bifor_traits.json": export_traits(out),
                      "bifor_contrast.json": export_contrast(out, mp)})
    files = {k: v for k, v in files.items() if v is not None}
    for name, obj in files.items():
        (site / name).write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False))
    man = site / "manifest.json"                      # keep the dashboard's file list in step
    if man.exists():
        m = json.loads(man.read_text())
        for name in [k for k in m.get("files", {}) if k.startswith("bifor_")]:
            if name not in files:
                m["files"].pop(name)
        for name, obj in files.items():
            m.setdefault("files", {})[name] = {"provenance": obj["provenance"], "source": obj["source"],
                                               "bytes": (site / name).stat().st_size}
        man.write_text(json.dumps(m))
    say(f"{len(files)} files -> {site}: " + ", ".join(files))
    if wo:
        say("weather-only build: " + RESTRICTED_NOTE)


# --------------------------------------------------------------------------- all
def cmd_all(a):
    steps = [("ingest", cmd_ingest), ("clock-check", cmd_clock), ("transpiration", cmd_transpiration),
             ("weather-adjust", cmd_weather_adjust), ("thermal-time", cmd_thermal), ("stress", cmd_stress),
             ("traits", cmd_traits), ("camera-contrast", cmd_contrast)]
    for name, fn in steps:
        say(f"\n==== {name}")
        if name == "clock-check" and not (a.daily_summary or (Path(a.outdir) / "daily_summary.csv").exists()):
            say("daily_summary.csv not found, skipped"); continue
        if name in ("weather-adjust", "stress", "camera-contrast") and not pick_indices(Path(a.outdir), a.indices).exists():
            say("indices table not found, skipped"); continue
        try:
            fn(a)
        except SystemExit as e:
            say(f"skipped: {e}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    def add(name, fn):
        s = sub.add_parser(name); s.add_argument("--outdir", default=str(DEFAULT_OUT)); s.set_defaults(fn=fn)
        return s
    s = add("ingest", cmd_ingest); s.add_argument("--bifor-dir", required=True)
    s = add("clock-check", cmd_clock); s.add_argument("--daily-summary")
    s = add("transpiration", cmd_transpiration); s.add_argument("--boot", type=int, default=300)
    s = add("weather-adjust", cmd_weather_adjust); s.add_argument("--indices"); s.add_argument("--indices-list", nargs="+")
    s = add("thermal-time", cmd_thermal); s.add_argument("--onsets", nargs="+", help="e.g. 245=2026-05-07")
    s = add("stress", cmd_stress); s.add_argument("--indices-list", nargs="+")
    s.add_argument("--drop", type=float, default=2.0, help="soil moisture fall (points) that defines a dry spell")
    s.add_argument("--leaf-from", default="2026-04-15", help="ignore dry spells before this day (no leaves yet)")
    s = add("traits", cmd_traits)
    s = add("camera-contrast", cmd_contrast); s.add_argument("--map", nargs="+", default=DEFAULT_MAP)
    s.add_argument("--indices-list", nargs="+")
    s.add_argument("--before-end", default="2026-04-01"); s.add_argument("--after-start", default="2026-05-15")
    s = add("dashboard", cmd_dashboard); s.add_argument("--site-dir", default=str(DEFAULT_OUT.parent / "public" / "data"))
    s.add_argument("--weather-only", action="store_true", help="leave out results built on team-only BIFoR data")
    s.add_argument("--map", nargs="+", default=DEFAULT_MAP)
    s = add("all", cmd_all); s.add_argument("--bifor-dir", required=True); s.add_argument("--daily-summary")
    s.add_argument("--indices"); s.add_argument("--indices-list", nargs="+"); s.add_argument("--onsets", nargs="+")
    s.add_argument("--boot", type=int, default=300); s.add_argument("--drop", type=float, default=2.0)
    s.add_argument("--leaf-from", default="2026-04-15")
    s.add_argument("--map", nargs="+", default=DEFAULT_MAP); s.add_argument("--before-end", default="2026-04-01")
    s.add_argument("--after-start", default="2026-05-15")
    a = p.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
