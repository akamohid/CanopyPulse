"""Data-contract tests for the dashboard JSON in public/data (written by tools/prepare_data.py).
They check that the published numbers are internally consistent. Test IDs (DT-xx) match the Test Plan."""
import json
import re
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "public" / "data"
FILES = sorted(p for p in DATA.glob("*.json"))
load = lambda name: json.loads((DATA / name).read_text(encoding="utf-8"))


# DT-01
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_file_has_provenance_envelope(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    if path.name == "manifest.json":
        return
    assert {"provenance", "source", "data"} <= set(d)
    assert d["provenance"] in {"result", "sample", "reference", "illustrative"}


# DT-02
def test_inventory_counts_add_up():
    inv = load("overview.json")["data"]["inventory"]
    assert inv["files_ok"] + inv["files_unreadable"] == inv["files_total"]
    assert sum(inv["by_type"].values()) == inv["files_ok"]
    assert sum(inv["usable_by_camera"].values()) == inv["usable_total"]
    assert inv["calendar_days"] - len(inv["missing_days"]) == inv["days_with_data"]["245"]


# DT-03
def test_all_36_indices_and_tile_counts():
    ov = load("overview.json")["data"]
    assert len(ov["indices"]) == 36
    for cam in ("245", "246"):
        assert 0 < ov["tiles_good"][cam] <= ov["tiles_total"][cam]


# DT-04
def test_model_runs_cover_every_index_camera_cut_and_horizon():
    m = load("models.json")["data"]
    for run in m["runs"]:
        assert run["indices"] == 36
        assert run["cases"] == 36 * 2 * 4 * 3
    assert len(m["rows"]) == 3 * 864
    assert len(m["rolling_eval"]) == 36


# DT-05
def test_gp_onset_intervals_are_ordered():
    for r in load("phenology.json")["data"]["gp_adj"]:
        if r["onset_median"]:
            assert r["onset_5pct"] <= r["onset_median"] <= r["onset_95pct"]


# DT-06
def test_published_text_uses_plain_punctuation():
    bad = re.compile("[—–“”‘’]")
    for path in FILES:
        text = json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False)
        hits = bad.findall(text)
        assert not hits, f"{path.name} contains {set(hits)}"
