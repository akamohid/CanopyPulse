"""Unit tests for the analysis modules: sun elevation, spatial statistics, forecasting helpers.
Test IDs (UT-xx) match the Test Plan document. The LSTM itself needs PyTorch and is covered by the
full-run evidence instead (see the Test Plan, ST-07)."""
import numpy as np
import pandas as pd
import pytest

import advanced_ts as at
import intraday_ts as it
import ts_models as tm


# UT-15
def test_solar_elevation_reference_values():
    lat, lon = 52.80, -2.30
    noon_june = it.solar_elevation(pd.to_datetime(["2026-06-21 12:10"]), lat, lon)[0]
    noon_dec = it.solar_elevation(pd.to_datetime(["2026-12-21 12:10"]), lat, lon)[0]
    night = it.solar_elevation(pd.to_datetime(["2026-06-21 00:00"]), lat, lon)[0]
    assert 59.5 < noon_june < 61.5          # 90 - 52.8 + 23.44
    assert 12.8 < noon_dec < 14.8           # 90 - 52.8 - 23.44
    assert night < 0


# UT-16
def test_moran_detects_clustered_and_rejects_random_pattern():
    xy = np.array([(r, c) for r in range(10) for c in range(10)], float)
    clustered = (xy[:, 1] >= 5).astype(float) + np.random.default_rng(0).normal(0, 0.1, 100)
    I, p, _ = at.moran(clustered, xy, perms=199)
    assert I > 0.5 and p < 0.05
    shuffled = np.random.default_rng(1).normal(size=100)
    I2, p2, _ = at.moran(shuffled, xy, perms=199)
    assert abs(I2) < 0.3 and p2 > 0.05


# UT-17
def test_holt_extrapolates_linear_trend():
    train = 2.0 + 0.5 * np.arange(40)
    assert tm.holt(train, 7) == pytest.approx(2.0 + 0.5 * (39 + 7), rel=0.02)


# UT-18
def test_make_windows_shapes_and_targets():
    T, D, L, H = 3, 40, 14, [1, 7, 14]
    Z = np.cumsum(np.ones((T, D)), axis=1)
    C = np.zeros(D)
    X, Y, O = tm.make_windows(Z, C, L, H)
    n_origins = D - max(H) - (L - 1)
    assert X.shape == (T * n_origins, L, 2) and Y.shape == (T * n_origins, 3)
    assert np.allclose(Y, [1, 7, 14])        # Z rises by exactly 1 per day
    Xs, _, _ = tm.make_windows(Z, C, L, H, S=np.ones((T, D)))
    assert Xs.shape[-1] == 3                  # spread channel added


# UT-19
def test_gp_fit_tracks_smooth_curve():
    t = np.arange(120, dtype=float)
    y = np.tanh((t - 80) / 10) + np.random.default_rng(2).normal(0, 0.05, t.size)
    g, mu, sd = tm.gp_fit(t, y)
    pred = g.predict(t[:, None]) * sd + mu
    assert np.sqrt(np.mean((pred - np.tanh((t - 80) / 10)) ** 2)) < 0.08
