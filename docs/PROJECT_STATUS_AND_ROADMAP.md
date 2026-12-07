# CanopyPulse: status, direction and what is needed to finish

Hyperspectral monitoring of a forest canopy at the BIFoR FACE site (two fixed cameras, IDs 245 and 246; 25-band snapshot mosaic, 665 to 975 nm; 1 January to 3 June 2026; about 120 GB).
This file answers three questions: **what has been done, where the project is heading, and what is still needed to reach the end.** For how to run the code, see `README.md`.

---

## 1. The aim and the research questions

The experiment has nine forest patches of about 30 m diameter: **3 elevated-CO2 (eCO2) arrays, 3 infrastructure controls (same towers, ambient air) and 3 undisturbed patches.**
The project turns the camera images into a reproducible pipeline and uses it to answer:

1. **Data question:** can 120 GB of mixed-format images be turned into clean, quality-controlled, analysis-ready tables? (Done.)
2. **Phenology question:** when does the canopy start to change in spring 2026, and how does it vary across the scene? (Largely done, with limits.)
3. **Treatment question:** does elevated CO2 change canopy timing or spectral response compared with the controls? (**Not yet possible: needs the patch labels.**)
4. **Method question:** which models are suited to this data (decomposition, Gaussian process, LSTM)? (Done: a validated method comparison.)
5. **Product question:** a dashboard others can use (CanopyPulse). (First version done.)

## 2. What has been done

| Stage | Result |
|---|---|
| Data understanding | Two cameras, three file formats; raw and cube files hold identical values (200 of 200 pairs), so cubes are redundant (about 60 GB) |
| Inventory and QC | 38,997 images read and classified by content; 20,778 usable frames (10,409 and 10,369); 152 of 154 days covered; 1 damaged file excluded |
| 8-bit discovery | January to 10 March images are 8-bit mosaics (8 of 8 sampled pass the pattern test); converted with x4; no visible step at 10 March |
| Camera stability | Camera 245 moved about 1 to 2 px (January to March vs April); camera 246 under 1 px; ROI masks follow the measured shift |
| ROIs | Automatic 24 by 24 px canopy tiles (84 and 99), towers, poles and shadows excluded; 69 and 98 kept after QC |
| Spectra | 610,472 tile-by-frame spectra; daily table of 25,050 rows |
| Band map | B00 to B24 = 665 to 975 nm, supported by the data (not yet confirmed against the sensor file) |
| Indices | 35 indices implemented from the BIFOR reference document, relative to 15 March to 15 April; 9 are unreliable without calibration |
| Phenology | Shared curve plus tile-specific differences; Gaussian-process onset 4 May (90% interval 24 April to 11 May); factor-model rise rate positive from 21 April (cam 245) and 14 April (cam 246) for the water index |
| Spatial structure | Tile differences are spatially coherent for all 28 index-camera combinations (Moran's I, p <= 0.017) |
| Forecast models | LSTM trained for all 36 index columns on GPU: beats "tomorrow = today" in 81% of cases but is practically tied with a linear model and fails on indices with a large sustained rise; rerun with the dense (sun-angle-adjusted plus spread) inputs did not improve it (0.19 to 0.15 median skill) |
| Dense frame-level stage | Run on the real frames: sun elevation explains only 0.2 to 2.6% of within-day variation and removes about 1% or less of day-to-day noise, so it is **not the main confound**; onset dates and zones are essentially unchanged for the water index |
| Dashboard | Branch-organised interactive dashboard, animated tile map, forecast-skill panel |
| Reproducibility | One-command run (`canopy_go.ps1`), resumable, path-independent, documented in `README.md` |

## 3. Honest status of each claim

| Claim | Status |
|---|---|
| Data processing, QC, ROIs, spectra, indices | Run end to end on the real data |
| Phenology onset and spatial zones | Run on the real data; interpretation limited (shared curve mixes canopy, sky and atmosphere) |
| LSTM comparison | Run on the real data; result is a valid negative or neutral result |
| Sun-angle correction (dense stage) | Run on the real frames; small effect; remaining confounds are cloud and atmospheric water vapour |
| Treatment versus control | **Not done**; tiles are unlabelled |
| Absolute reflectance and the nine unreliable indices | **Not done**; no calibration frames |

## 4. Direction

The project is moving from "build and validate the pipeline" to "answer the science question with it." The order of effort:

1. **Strengthen the single-season result** with what we already have (dense stage now done and found sun angle is a small effect; weather data is the next lever).
2. **Attach the experimental design** (patch labels) so the treatment question can be asked properly.
3. **Make the values physically meaningful** (calibration, weather) so the results are not only relative trends.
4. **Package and write up** (dashboard, reproducible code, report).

A central scientific point to keep in the report: a **shared illumination or atmospheric effect cancels out of within-scene comparisons.** Treatment-versus-control contrasts within a camera are therefore much more defensible than the absolute seasonal curve.

## 5. What is needed to carry it to the end

### A. From the BIFoR team (cannot be done by us)

| Item | Why it matters | Unblocks |
|---|---|---|
| Site plan: nine patches, IDs, types, coordinates | Label tiles by patch | Treatment versus control |
| Camera 245 and 246 mounting: position, height, direction, field of view (or patch outlines drawn on a camera image) | Map image regions to patches | Tile labels |
| 2026 CO2 delivery logs (which patches, when fumigation started) | Defines the treatment period; January to March can be a pre-treatment baseline | Before-after-control-impact design |
| Dark and white reference frames; exposure and gain per frame | Reflectance and absolute values | Nine unreliable indices, comparison with literature |
| Weather and radiation data (UTC) | Adjust the shared curve; test leaf-out against accumulated warmth | Separating canopy from sky and atmosphere |
| Ground truth: chlorophyll, phenology scores, leaf area index | Validate and calibrate the indices | Biological interpretation |
| Confirmation of the band map and UTC timestamps | Removes two assumptions | Index validity |
| A second season of images (for example 2025) | One season cannot teach a model a spring | Meaningful forecasting, year-to-year comparison |

### B. Work on our side

| # | Task | Needs | Effort |
|---|---|---|---|
| 1 | Optional LSTM ablation (`--no-spread`) to attribute the small drop seen with the dense inputs; otherwise stop investing in forecasting | Nothing new | Short |
| 2 | Tile-to-patch labelling tool and carrying labels into all tables | Patch outlines or site plan | Small |
| 3 | Treatment-versus-control model: mixed-effects, patch as the unit, three per group, January to March as baseline; report effect sizes and intervals, not only p-values | Labels, CO2 logs | Medium |
| 4 | Reflectance calibration and recomputation of all indices | Reference frames, exposure | Medium |
| 5 | Weather adjustment of the shared curve; growing-degree-day test | Weather data | Medium |
| 6 | Validation of indices against ground truth | Ground truth | Medium |
| 7 | Optional: intraday illumination model (deep learning on about 600,000 tile-frames to learn the response to sun elevation and cloud) | Nothing new | Medium, exploratory |
| 8 | Dashboard: add treatment view and calibrated values; deploy | Labels | Small |
| 9 | Final report and defence material: methods, results, limits, reproducibility | Everything above | Large |

### C. Minimum viable ending if the BIFoR data does not arrive

If items in A never arrive, the project can still be completed honestly with:
- the reproducible pipeline and QC (done),
- relative-index trends, shared-versus-local decomposition, onset estimates with uncertainty and spatial zones (done),
- the validated model comparison (done),
- the dense sun-angle stage once run on real frames,
- a clear statement of what could not be concluded (no treatment effect, no absolute values) and exactly what data would resolve it.

That outcome is a solid methods-and-pipeline thesis, not a CO2-effect result.

## 6. Risks and how they are handled

| Risk | Handling |
|---|---|
| Patch labels never arrive | Section 5C; frame the result as method plus relative phenology |
| Treatment effect is too small to detect with three patches per group | Report effect sizes and intervals; state the power limit up front |
| Sun-angle correction does not help on real frames | The raw and adjusted outputs are both kept and compared; report the comparison |
| Shared curve is mostly sky or atmosphere | Rely on within-scene contrasts; obtain weather data |
| LSTM stays poor | Already reported as a negative result; do not oversell forecasting |
| Hardware, environment or path changes | Resumable one-command run; paths set in one place; `rebase-paths` command |

## 7. Definition of done

- [x] Dense stage run on real frames and compared against the daily-mean results (small effect)
- [ ] Tiles labelled by patch (or a documented reason why not)
- [ ] Treatment-versus-control analysis done (or the limit stated)
- [ ] Indices calibrated (or all values clearly labelled relative)
- [ ] Final dashboard and one-command reproducibility check on a clean run
- [ ] Report: methods, results with uncertainty, limitations, future work
- [ ] Code and results archived (the `README.md`, this file, the scripts and the key tables)

## 8. Immediate next three actions

1. Install PyTorch in the `.venv`, run `canopy_lstm.ps1` and send back `lstm_share.zip` (and `deep_share.zip` if not yet sent).
2. Send the BIFoR team the list in section 5A.
3. When the patch outlines arrive, build the labelling tool and start the treatment-versus-control model.
