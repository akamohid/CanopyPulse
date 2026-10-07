# CanopyPulse: hyperspectral canopy monitoring at BIFoR FACE

Final-year project. Two fixed cameras (IDs **245** and **246**) with a 25-band snapshot-mosaic sensor (665 to 975 nm) record the forest canopy
at the BIFoR FACE site. This repository turns about 120 GB of images (1 January to 3 June 2026) into analysis-ready tables, vegetation
indices, phenology and time-series results, and an interactive dashboard.

Project folder on the analysis PC: `D:\# Mohid-FYP\canopy`  |  data: `D:\# Mohid-FYP\Dataset\Dataset 245` and `Dataset 246`

---

## 1. How to run everything (two commands)

```powershell
cd "D:\# Mohid-FYP\canopy"
# once: Python environment and packages
powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_setup.ps1"
# everything, in order (resumes automatically if interrupted; -Fresh redoes all from the raw images)
powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_go.ps1"
```

Switches for `canopy_go.ps1`: `-Fresh`, `-SkipDeep`, `-SkipLstm`, `-SkipModels`, `-Workers 6`. A PyTorch install is only needed for the LSTM stage
(GTX 1080 Ti: `pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126`; newer CUDA 13 builds do not support this card).
The same stages can be run one at a time with `python canopy_pipeline.py <command>` (see section 3).

Order that `canopy_go.ps1` follows: **setup check, pipeline (`canopy_run_all.ps1`), dashboard, Gaussian process + forecast comparison,
dense frame-level stage (`canopy_deep.ps1`), LSTM for all indices (`canopy_lstm.ps1`), final dashboard.**

## 2. Files

| File | What it does |
|---|---|
| `canopy_pipeline.py` | The main pipeline: every processing command (quality control, ROIs, spectra, indices, phenology) plus wrappers for the stages below |
| `canopy_setup.ps1` | One-time setup: Python, `.venv`, packages, file and data checks |
| `canopy_go.ps1` | One command for the whole sequence |
| `canopy_run_all.ps1` | Pipeline stages A to D (inventory to phenology) |
| `intraday_ts.py` | Dense stage: frame-level sun-angle correction and the daywise detail table |
| `advanced_ts.py` | Dynamic-factor model (Kalman smoother), tile loadings and spatial phenology zones |
| `ts_models.py` | Gaussian-process trend, forecast comparison, global LSTM |
| `canopy_deep.ps1`, `canopy_lstm.ps1` | Runners for the dense stage and for the LSTM over all indices |
| `build_dashboard.py` | Builds `canopy_dashboard.html` (self-contained, opens offline) |

## 3. What the pipeline does, step by step

1. **Inventory and quality control** (`inventory`): reads every image, classifies it by content (not by name), flags dark, saturated and non-mosaic frames, and picks one usable image per timestamp. The 2026 data has three formats (8-bit PNG/TIFF until 10 March, 16-bit raw and cube TIFF from 10 March). Raw and cube files hold the same values (200 of 200 sampled pairs identical), so cubes are skipped.
2. **8-bit images are real mosaics** (`check-8bit`): the January to early-March 8-bit images pass a 25-position pattern test (8 of 8). They are converted to 10-bit equivalent counts (x4), and the switch on 10 March leaves no visible step.
3. **Daily summary and analysis window** (`daily-summary`): midday frames, 10:00 to 14:00 UTC.
4. **Camera movement** (`track-shift`): daily image shift against a reference day. Camera 245 sat about 1 to 2 px away from its April position in January to March; camera 246 stayed within about 1 px. ROI masks follow the shift.
5. **ROIs** (`auto-rois`): fully automatic 24 by 24 px canopy tiles with towers, poles and shadows excluded (84 tiles on 245, 99 on 246). Interactive drawing (`draw-rois`) is available.
6. **Spectra** (`roi-spectra`): median 25-band spectrum per tile per frame (610,472 rows).
7. **Tile quality control** (`tile-qc`): drops sky or clipped tiles (69 and 98 tiles kept) and writes the daily table.
8. **Indices** (`indices`): all 35 indices of the BIFOR reference document, relative to a 15 March to 15 April reference period, because no calibration frames exist yet. Band map: cube band *i* = B*i* (665 nm + 12.9 nm steps), supported by the data. Nine indices (MTCI, Maccioni, IRECI, S2REP, REP_LE, REP_extrap, REDSI, MRESRI, TTVI) are unreliable in relative mode.
9. **Phenology** (`phenology`): shared camera curve, change-point onset, tile-specific rise.
10. **Dense frame-level stage** (`deep`): uses all frames, not only daily means. Within a day the canopy does not change, so any within-day change is illumination. The within-day response to solar elevation is measured and every frame is moved to one reference elevation (`indices_daily_adj.csv`). Each tile-day also gets its frame spread and frame count, used as measurement uncertainty. **Tested on synthetic frames (removed 94 to 104% of a planted sun-angle effect) and run on the real frames: the within-day response to sun elevation is small (it explains 0.2 to 2.6% of within-day variation; day-to-day noise falls by about 1% or less, about 4% for kNDVI), so sun elevation is not what drives the seasonal rise.**
11. **Dynamic-factor model** (`advanced_ts.py`): every tile = shared scene factor times its own loading + residual. The shared factor is a trend plus short-memory weather component fitted by maximum likelihood, giving 95% bands, a rise-rate curve and an onset date. Tiles are clustered into spatial zones and tested with Moran's I.
12. **Time-series models** (`ts_models.py`): Gaussian process, rolling-origin forecast comparison, global multi-tile LSTM trained for all 36 index columns.
13. **Dashboard** (`build_dashboard.py`): animated tile map, index explorer grouped by branch (chlorophyll and nitrogen, photosynthesis and GPP, canopy structure, stress and water), spectral waterfall, shared-event table, forecast-skill panel.

## 4. Results so far

**Data.** 38,997 images; 152 of 154 days covered (3 and 4 January missing); 20,778 usable frames (10,409 camera 245, 10,369 camera 246), 6,892 in the 10:00 to 14:00 UTC window. One camera-246 file is unreadable (damaged TIFF) and excluded. Timestamps are very likely UTC. Auto-exposure keeps the median brightness near 47 to 50% of full scale, so raw counts are not comparable over time without exposure data.

**Phenology.** 92 to 98% of each tile's curve is the camera-wide curve, which mixes canopy change with sky, illumination and atmospheric water vapour. The water index (R897/R962) is flat until late April and then rises. The dynamic-factor model finds the rise rate confidently above zero from **21 April (camera 245) and 14 April (camera 246)**; the Gaussian process puts the crossing of the reference level at **4 May** (90% interval 24 April to 11 May) for both cameras. NDRE gives 30 April on camera 245. Most chlorophyll-type indices show no onset at 95% confidence (their rise is weak against the weather noise).

**Spatial structure.** Tile differences from the scene are spatially coherent (Moran's I significant, p <= 0.017, for all 28 index-by-camera combinations; I up to 0.72), so canopy zones differ. A shared illumination effect cannot create this, so it is the most robust result.

**LSTM (36 indices, GPU, 4 forecast start dates, 3 seeds).** Against "tomorrow = today" the LSTM wins 81% of cases (median skill 0.15); a linear (ridge) model on the same inputs wins 75% (0.18); the LSTM beats the linear model in 59% of cases, but the two are practically tied on average. It helps most for noisy chlorophyll and photosynthesis indices (skill about 0.17 to 0.23) and fails on indices with a large sustained rise (R936 -0.92, WI_WBI -0.52, ISI -0.27): the training period before each start date contains no rise. Validation loss bottoms out after a few epochs (overfitting, handled by early stopping). One season cannot teach a model a spring. A rerun with the sun-angle-adjusted data and the within-day frame spread as an extra input did not help: median skill for the 14 affected indices fell from 0.19 to 0.15 (the linear model fell from 0.17 to -0.05), while the 22 unchanged indices reproduced exactly. Denser data does not replace extra seasons.

## 5. Limitations (state these in the report)

- No dark or white reference frames: index values are relative to a reference period, so they show trends, not absolute values.
- The shared curve cannot be separated from sky and atmosphere without weather data or a reference target.
- Tiles are fixed image regions, not trees or experimental patches; `array_id` and `treatment` are still `unlabelled`.
- One season only; neighbouring forecast windows overlap and both cameras share the same weather.
- The band map is well supported by the data but not confirmed against the sensor filter file.
- The sun-angle correction assumes the elevation response does not depend on canopy state or sky. It rules out sun elevation as the main confound, but not cloud, atmospheric water vapour or other day-level effects.
- Site coordinates used for sun elevation are approximate defaults (52.80 N, 2.30 W); pass the exact values with `-Lat` / `-Lon`.

## 6. Still needed from the BIFoR team

1. Site plan: the nine patches (3 elevated CO2, 3 infrastructure control, 3 undisturbed), IDs and coordinates.
2. Camera 245 and 246 mounting: position, height, direction, field of view (or patch outlines marked on a camera image).
3. 2026 CO2 delivery logs (which patches, and when fumigation started).
4. Dark and white reference frames, and exposure and gain per frame.
5. Weather and radiation data.
6. Confirmation of the band map and the UTC timestamps; ideally a second season of images.

## 7. Next steps

1. Optional ablation: rerun the LSTM for the 14 adjusted indices with `--no-spread` to see whether the spread channel or the adjustment caused the small drop. Then stop investing in forecasting and move to the BIFoR-dependent analyses.
2. Label the tiles by patch once the site plan arrives, then compare treatment and control with a mixed-effects model (patch as the unit; January to March as the pre-fumigation baseline).
3. Calibrate to reflectance when reference frames arrive (unlocks the nine unreliable indices).
4. Adjust the shared curve with weather data and test leaf-out against accumulated warmth.
5. Optional deep-learning use of the dense data: an intraday illumination model (learn how indices move with sun elevation and cloud from about 600,000 tile-frames) to separate illumination from canopy change.
