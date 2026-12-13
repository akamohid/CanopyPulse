"""Unit tests for the BIFoR data stage (bifor_data.py) and the multimodal model inputs (multimodal.py).
All inputs are small synthetic tables, so the tests run in seconds without the BIFoR files."""
import numpy as np
import pandas as pd
import pytest

import bifor_data as bd


def weather_frame(days=400, start="2025-10-01", seed=0):
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=days * 48, freq="30min")
    doy = t.dayofyear.to_numpy()
    temp = 8 - 6 * np.cos(2 * np.pi * (doy - 15) / 365) + rng.normal(0, 1, len(t))
    elev = bd.solar_elevation(t)
    par = np.where(elev > 0, bd.clear_sky_par(np.clip(elev, 5, None)) * rng.uniform(0.2, 1, len(t)), 0)
    rain = np.where(rng.random(len(t)) < 0.03, rng.uniform(0.2, 3, len(t)), 0.0)
    vpd = np.clip(0.2 + 0.05 * temp + rng.normal(0, 0.05, len(t)), 0, None)
    return pd.DataFrame({"time": t, "pcpn": rain, "air_temp": temp, "air_temp_min": temp - 0.2,
                         "air_temp_max": temp + 0.2, "RH": 80.0, "WS": 2.0, "PAR": par, "net_rad": par / 2,
                         "SVP": 1.2, "VPD": vpd})


def test_ut20_solar_noon_matches_elevation_peak():
    for day in ["2026-01-15", "2026-04-01", "2026-06-21"]:
        t = pd.date_range(day, periods=24 * 60, freq="1min")
        peak = t[np.argmax(bd.solar_elevation(t))]
        noon = bd.solar_noon_h([pd.Timestamp(day)])[0]
        assert abs((peak.hour + peak.minute / 60) - noon) * 60 < 2.0


def test_ut21_clear_sky_par_shape():
    v = bd.clear_sky_par([1, 10, 30, 60])
    assert np.isnan(v[0])
    assert v[1] < v[2] < v[3]
    assert 1500 < v[3] < 2300


def test_ut22_daily_drivers_accumulate_and_reset():
    w30, d = bd.weather_tables(weather_frame())
    assert (d["gdd_inc"] >= 0).all()
    jan1 = d[d["day"] == "2026-01-01"].iloc[0]
    assert jan1["gdd5"] == pytest.approx(jan1["gdd_inc"])          # resets on 1 January
    assert d[d["year"] == 2026]["gdd5"].is_monotonic_increasing
    nov1 = d[d["day"] == "2025-11-01"].iloc[0]
    assert nov1["chill_days"] in (0, 1)                             # chilling restarts on 1 November
    assert d["clearness_win"].dropna().between(0, 1.5).all()
    assert d["rain_7d"].iloc[10] == pytest.approx(d["rain"].iloc[4:11].sum())


def test_ut23_clock_check_detects_utc_and_local_time():
    days = pd.date_range("2026-01-01", "2026-06-01")
    noon = bd.solar_noon_h(days)
    half = 4.0
    utc = pd.DataFrame({"camera": "245", "day": days, "first_light_h": noon - half, "last_light_h": noon + half})
    v = bd.clock_verdict(bd.clock_table(utc))
    assert v["verdict"].iloc[0].startswith("UTC")
    local = utc.copy()
    jump = local["day"] >= bd.DST_2026
    local.loc[jump, ["first_light_h", "last_light_h"]] += 1.0       # a clock on UK local time
    v2 = bd.clock_verdict(bd.clock_table(local))
    assert v2["verdict"].iloc[0].startswith("CHECK")
    assert v2["jump_min"].iloc[0] == pytest.approx(60, abs=1)


def test_ut24_hinge_fit_recovers_break():
    rng = np.random.default_rng(1)
    t = np.arange(60, 160, dtype=float)
    y = 0.05 + 0.01 * np.clip(t - 120, 0, None) + rng.normal(0, 0.01, len(t))
    t0, a, b, sd = bd.hinge_fit(t, y, 91, 151)
    assert abs(t0 - 120) <= 3 and b == pytest.approx(0.01, rel=0.2)


def test_ut25_transpiration_onset_on_dry_days_only():
    days = pd.date_range("2026-03-01", "2026-06-10")
    doy = days.dayofyear.to_numpy()
    rng = np.random.default_rng(2)
    dd = 0.03 + 0.01 * np.clip(doy - 125, 0, None) + rng.normal(0, 0.008, len(days))
    soil = pd.DataFrame({"day": days, "array": "A1", "sensor": "WET150", "depth": 0.2, "drawdown": dd})
    rain = np.where(np.arange(len(days)) % 5 == 0, 4.0, 0.0)
    soil.loc[rain > 0, "drawdown"] = 1.0                             # rainy days carry nonsense; must be ignored
    drv = pd.DataFrame({"day": days, "rain": rain})
    r = bd.transpiration_onsets(soil, drv, n_boot=50)
    row = r.iloc[0]
    assert abs(row["onset_doy"] - 125) <= 4 and row["rises"] and not row["at_edge"]
    assert pd.Timestamp(row["onset_5pct"]) <= pd.Timestamp(row["onset"]) <= pd.Timestamp(row["onset_95pct"])


def test_ut26_weather_adjust_removes_sky_noise_keeps_season():
    rng = np.random.default_rng(3)
    days = pd.date_range("2026-01-01", "2026-06-01")
    k = rng.uniform(0.1, 0.9, len(days)); vap = rng.normal(0.9, 0.2, len(days))
    season = 0.2 / (1 + np.exp(-(np.arange(len(days)) - 120) / 6))
    rows = []
    for roi in range(30):
        y = season + 0.05 * (k - k.mean()) / k.std() + rng.normal(0, 0.005, len(days))
        rows.append(pd.DataFrame({"camera": "245", "roi_id": roi, "day": days, "X": y}))
    d = pd.concat(rows, ignore_index=True)
    drv = pd.DataFrame({"day": days, "clearness_win": k, "vap_win": vap})
    adj, s = bd.weather_adjust(d, drv, ["X"])
    row = s.iloc[0]
    assert row["r2_week_out"] > 0.8 and row["noise_reduction_pct"] > 50
    late = adj[adj["day"] >= "2026-05-15"]["X"].mean() - adj[adj["day"] < "2026-03-01"]["X"].mean()
    assert late == pytest.approx(0.2, abs=0.02)                     # the seasonal rise survives


def test_ut27_dry_spell_detection():
    days = pd.date_range("2026-04-01", "2026-06-10")
    vwc = np.full(len(days), 25.0)
    i0 = days.get_loc(pd.Timestamp("2026-05-20"))
    vwc[i0:i0 + 10] = 25 - 0.5 * np.arange(10)
    vwc[i0 + 10:] = vwc[i0 + 9]
    site = pd.DataFrame({"day": days, "soil_vwc_20cm": vwc})
    drv = pd.DataFrame({"day": days, "rain": 0.0})
    sp = bd.dry_spells(site, drv)
    assert len(sp) == 1 and sp[0][0] <= pd.Timestamp("2026-05-24") <= sp[0][1]
    wet = drv.copy(); wet.loc[(wet["day"] >= "2026-05-18") & (wet["day"] <= "2026-06-05"), "rain"] = 3.0
    assert bd.dry_spells(site, wet) == []                           # a fall with rain is not a dry spell


def test_ut28_paired_trait_difference_from_2017():
    years = list(range(2015, 2027))
    tab = pd.DataFrame([{"year": y, "treatment": t, "v": base + (-1.0 if t == "eCO2" and y >= 2017 else 0.0)}
                        for y in years for t, base in (("eCO2", 15.0), ("aCO2", 15.0))])
    r = bd.paired_years(tab, "v", "test")
    assert r["n_years"] == 10 and r["mean_difference"] == pytest.approx(-1.0) and r["years_lower"] == 10


def test_ut29_baci_recovers_step():
    days = pd.date_range("2026-01-01", "2026-06-01")
    rng = np.random.default_rng(4)
    rows = []
    for cam, step in (("246", 0.1), ("245", 0.0)):
        y = 0.5 + rng.normal(0, 0.01, len(days)) + np.where(days >= "2026-05-15", step, 0.0)
        rows.append(pd.DataFrame({"camera": cam, "day": days, "X": y}))
    r = bd.baci(pd.concat(rows), "X", "246", "245", pd.Timestamp("2026-04-01"), pd.Timestamp("2026-05-15"),
                pd.Timestamp("2026-06-01"))
    assert r["effect"] == pytest.approx(0.1, abs=0.02) and r["ci5"] > 0


def test_ut30_multimodal_windows_and_gain():
    mm = pytest.importorskip("multimodal")
    T, n, k, L, F = 5, 60, 3, 14, 14
    Z = np.arange(T * n, dtype=float).reshape(T, n); C = Z.mean(0); D = np.arange(n * k, dtype=float).reshape(n, k)
    X, Fu, Y, O = mm.windows(Z, C, D, L, F)
    assert X.shape[1:] == (L, 2 + k) and Fu.shape[1:] == (F, k) and Y.shape[1] == len(mm.H)
    i = 0; o = O[i]
    assert X[i, -1, 2] == D[o, 0] and Fu[i, 0, 0] == D[o + 1, 0]    # past ends at the origin, future starts after it
    err = {"persistence": np.ones((8, 3)), "a": np.full((8, 3), 0.5)}
    g, lo, hi = mm.gain_vs(err, "a", "a", 0, np.repeat([0, 1, 2, 3], 2), n_boot=20)
    assert g == 0 and lo == 0 and hi == 0
