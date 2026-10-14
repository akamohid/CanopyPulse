"""Unit tests for the image-reading and spectral core of canopy_pipeline.py.

All inputs are small synthetic arrays, so these tests run in seconds and need no dataset.
Test IDs (UT-xx) match the Test Plan document.
"""
import argparse
import json

import numpy as np
import pandas as pd
import pytest
import tifffile

import canopy_pipeline as cp


def make_mosaic(seed=0, dtype=np.uint16, shift=6):
    """A 1088 x 2048 frame with a different gain on each of the 25 mosaic positions."""
    rng = np.random.default_rng(seed)
    gains = np.linspace(0.4, 1.0, 25).reshape(5, 5)
    base = rng.integers(200, 800, size=(1088, 2048))
    tiled = np.tile(gains, (1088 // 5 + 1, 2048 // 5 + 1))[:1088, :2048]
    dn = np.clip(base * tiled, 0, 1023).astype(np.uint16)
    if dtype == np.uint8:
        return (dn // 4).astype(np.uint8)
    return (dn << shift).astype(np.uint16)


# UT-01
def test_mosaic_to_cube_shape_and_band_order():
    raw = make_mosaic()
    cube = cp.mosaic_to_cube(raw)
    assert cube.shape == cp.EXPECTED_CUBE == (25, 217, 409)
    for b in (0, 7, 24):
        r, s = divmod(b, 5)
        assert np.array_equal(cube[b], raw[r:1085:5, s:2045:5])


# UT-02
@pytest.mark.parametrize("arr, expected", [
    ((np.arange(1024, dtype=np.uint16) << 6), (6, 1023)),          # 10-bit stored in 16 bits
    (np.arange(256, dtype=np.uint8), (0, 255)),                      # 8-bit frame
    (np.arange(1024, dtype=np.uint16), (0, 1023)),                   # unshifted 10-bit frame
])
def test_bit_depth_detection(arr, expected):
    assert cp.bit_info(arr) == expected


# UT-03
def test_unshift_recovers_counts():
    counts = np.array([0, 1, 512, 1023], np.uint16)
    restored, shift = cp.unshift(counts << 6)
    assert shift == 6 and np.array_equal(restored, counts)


# UT-04
def test_classify_by_content_not_name():
    assert cp.classify(np.zeros((1088, 2048), np.uint16))[0] == "mosaic"
    assert cp.classify(np.zeros((1088, 2048), np.uint8))[0] == "mosaic8"
    assert cp.classify(np.zeros((100, 100), np.uint8))[0] == "gray"
    kind, cube = cp.classify(np.zeros((217, 409, 25), np.uint16))
    assert kind == "cube" and cube.shape == (25, 217, 409)
    assert cp.classify(np.zeros((50, 60, 3), np.uint8))[0] == "rgb"


# UT-05
def test_parse_name_and_camera_folder(tmp_path):
    p = tmp_path / "Dataset 245" / "2026" / "45-image_20260601_084245_raw.tiff"
    info = cp.parse_name(p)
    assert info["camera"] == "245"
    assert info["timestamp"] == pd.Timestamp("2026-06-01 08:42:45")
    assert info["suffix"] == "raw" and info["ext"] == ".tiff"
    assert cp.parse_name(tmp_path / "notes.txt") is None


# UT-06
def test_load_spectral_raw_cube_and_8bit_agree(tmp_path):
    raw16 = make_mosaic(seed=1)
    tifffile.imwrite(tmp_path / "45-image_20260401_120000_raw.tiff", raw16)
    tifffile.imwrite(tmp_path / "45-image_20260401_120000_cube.tiff", cp.mosaic_to_cube(raw16))
    a, ia = cp.load_spectral(tmp_path / "45-image_20260401_120000_raw.tiff")
    b, ib = cp.load_spectral(tmp_path / "45-image_20260401_120000_cube.tiff")
    assert ia["image_type"] == "mosaic" and ib["image_type"] == "cube"
    assert np.array_equal(a, b)                      # raw and cube carry identical values
    assert a.max() <= 1023                           # back on the 10-bit scale

    raw8 = make_mosaic(seed=1, dtype=np.uint8)
    tifffile.imwrite(tmp_path / "45-image_20260101_120000.tiff", raw8)
    c, ic = cp.load_spectral(tmp_path / "45-image_20260101_120000.tiff")
    assert ic["image_type"] == "mosaic8"
    assert np.array_equal(c, cp.mosaic_to_cube(raw8.astype(np.uint16) * cp.SCALE_8BIT))


# UT-07
def test_mosaic_pattern_separates_mosaic_from_plain_picture():
    real = make_mosaic().astype(float)
    flat = np.full((1088, 2048), 500.0) + np.random.default_rng(2).normal(0, 5, (1088, 2048))
    assert cp.mosaic_pattern(real).std() > cp.MIN_PATTERN_SPREAD
    assert cp.mosaic_pattern(flat).std() < cp.MIN_PATTERN_SPREAD


# UT-08
def test_calibrate_white_reference_gives_its_reflectance():
    dark = np.full((25, 4, 4), 10.0)
    white = np.full((25, 4, 4), 810.0)
    out = cp.calibrate(white, dark=dark, white=white, white_reflectance=0.99)
    assert np.allclose(out, 0.99)
    rel = cp.calibrate(white, dark=dark)                       # no white frame: counts only
    assert np.allclose(rel, 800.0)


WL = np.array(cp.NOMINAL_WL, float) if hasattr(cp, "NOMINAL_WL") else 665 + 12.9 * np.arange(25)


def spectra_frame(values):
    return pd.DataFrame([{f"med_b{i:02d}": v for i, v in enumerate(row)} for row in values])


# UT-09
def test_indices_on_flat_spectrum():
    out = cp.compute_indices(spectra_frame([[0.5] * 25]), WL).iloc[0]
    assert out["NDVI"] == pytest.approx(0.0)
    assert out["NDRE"] == pytest.approx(0.0)
    assert out["SR705"] == pytest.approx(1.0)
    assert out["WI_WBI"] == pytest.approx(1.0)
    assert out.shape[0] == 36                                   # 36 index columns


# UT-10
def test_indices_match_hand_formulas_on_vegetation_like_spectrum():
    spec = np.where(WL < 700, 0.05, np.where(WL < 760, 0.05 + (WL - 700) * 0.006, 0.42))
    df = spectra_frame([spec])
    out = cp.compute_indices(df, WL).iloc[0]
    R = lambda nm: spec[int(np.argmin(np.abs(WL - nm)))]
    assert out["NDVI"] == pytest.approx((R(794) - R(665)) / (R(794) + R(665)))
    assert out["CIre"] == pytest.approx(R(755) / R(717) - 1)
    assert out["NIRv"] == pytest.approx(out["NDVI"] * R(794))
    assert out["NDVI"] > 0.7


# UT-11
def test_relative_mode_makes_reference_period_flat(tmp_path):
    rng = np.random.default_rng(3)
    rows = []
    for day in pd.date_range("2026-03-01", "2026-05-31"):
        for roi in (1, 2):
            spec = (300 + 20 * np.arange(25)) * (1 + 0.02 * rng.normal())
            rows.append({"camera": "245", "roi_id": roi, "day": day, **{f"med_b{i:02d}": v for i, v in enumerate(spec)}})
    pd.DataFrame(rows).to_csv(tmp_path / "spectra_daily.csv", index=False)
    (tmp_path / "band_map.json").write_text(json.dumps({"wavelengths_nm": list(WL)}))
    a = argparse.Namespace(spectra=str(tmp_path / "spectra_daily.csv"), band_map=str(tmp_path / "band_map.json"),
                           out=str(tmp_path / "indices.csv"), relative_ref=["2026-03-15", "2026-04-15"], ref_reflectance=0.5)
    cp.cmd_indices(a)
    res = pd.read_csv(tmp_path / "indices.csv", parse_dates=["day"])
    ref = res[(res.day >= "2026-03-15") & (res.day <= "2026-04-15")]
    assert abs(ref["NDVI"].median()) < 0.01                    # the reference window is treated as flat
    assert abs(ref["WI_WBI"].median() - 1) < 0.01


# UT-12
def test_hockey_stick_finds_planted_onset():
    t = np.arange(150, dtype=float)
    y = 1.0 + 0.01 * np.clip(t - 110, 0, None) + np.random.default_rng(4).normal(0, 0.005, t.size)
    tb, slope, gain = cp._hockey_stick(t, y, 60, 140)
    assert abs(tb - 110) <= 3 and slope == pytest.approx(0.01, rel=0.15) and gain > 0.9


# UT-13
def test_measure_shift_recovers_known_offset():
    rng = np.random.default_rng(5)
    img = cv_img = (rng.random((217, 409)) * 255).astype(np.float32)
    import cv2
    img = cv2.GaussianBlur(img, (0, 0), 2)
    moved = np.roll(np.roll(img, 2, axis=1), -1, axis=0)
    dx, dy, resp = cp.measure_shift(img, moved)
    assert round(dx) == 2 and round(dy) == -1 and resp > 0.3


# UT-14
def test_tiles_avoid_dark_structures():
    img = np.full((217, 409), 600.0, np.float32) + np.random.default_rng(6).normal(0, 3, (217, 409)).astype(np.float32)
    img[:, 200:206] = 50.0                                      # a dark pole down the middle
    labels, table = cp.make_tile_labels(img, tile=24)
    assert len(table) > 0
    assert (labels[:, 200:206] == 0).all()                       # no ROI pixel on the pole
    assert labels[:6].max() == 0 and labels[:, :6].max() == 0    # margins stay clear
    assert (table["valid_frac"] >= 0.65).all()
