# Tests

Two kinds of automated test live here. Neither needs the image dataset.

| Suite | What it checks | Command |
|---|---|---|
| `test_pipeline_core.py` (UT-01 to UT-14) | Reading, bit depth, demosaicing, file naming, QC pattern test, calibration, all 36 indices, relative mode, onset finder, shift tracking, tile masks | `python -m pytest tests -v` |
| `test_analysis_models.py` (UT-15 to UT-19) | Sun elevation, Moran's I, Holt, LSTM input windows, Gaussian process | same |
| `test_bifor_data.py` (UT-20 to UT-30) | Solar noon, clear-sky PAR, daily drivers, clock check, hinge onset, soil onset, weather adjustment, dry spells, trait pairing, camera contrast, multimodal windows | same |
| `test_dashboard_data.py` (DT-01 to DT-06) | Provenance envelope on every JSON file, counts that must add up, 36 indices, 864 forecast cases per run, onset intervals in order, plain punctuation | same |
| `e2e/dashboard_ui_check.py` (58 checks) | Clicks through the built dashboard in Chromium: themes, tooltips, tables, routing, search, tile map, player, tabs, index images (colour, hover value, composites, gallery, season strip), CSV upload, sidebar, mobile drawer, the seven BIFoR pages, stress map, soil arrays, console errors, no outside requests | see below |

Dashboard checks:

```
npm run build
node scripts/serve.mjs dist 4173 /canopypulse-dashboard/
python tests/e2e/dashboard_ui_check.py
```

Needs `pip install pytest playwright` and `python -m playwright install chromium` once.
The latest outputs are kept in `docs/test-evidence/`.
