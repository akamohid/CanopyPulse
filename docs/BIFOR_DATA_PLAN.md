# CanopyPulse plan: BIFoR ground truth and meteorological data

**Project:** Multimodal Deep Learning for Hyperspectral Canopy Stress Monitoring at BIFoR FACE
**Team:** Mohid Arshad, Mohammad Hasnain, Tahir Mehmood. **Supervisor:** Dr. Zuhair Zafar. **Co-supervisor:** Dr. Muhammad Moazam Fraz.
**Status:** written on 9 December 2026, after the BIFoR data arrived. All of this work, including the multimodal models and the dashboard pages, is done before the mid defence. The mid defence documents get updated from this plan.

**Decisions (9 December 2026):** camera 245 faces A5 (aCO2) and camera 246 faces A6 (eCO2); the owners below are confirmed; the dashboard shows all results, including those built on team-only data.

We now have all the data we will get: the camera images (1 January to 3 June 2026) and the BIFoR "Requested-datasets" delivery. This plan sets out what we can get out of both, in what order, who does what, and the code that does it.

---

## 1. What arrived and what overlaps with the images

| Dataset | Period | Detail | Overlaps the camera period? | Access (contributors table) |
|---|---|---|---|---|
| Weather | 1 Jan 2021 to 31 Oct 2026 | 30 min, site mean: air temperature, rain, RH, VPD, PAR, net radiation, wind, pressure | Yes, fully (PAR 99.4% complete) | Open |
| Soil 2026 | 1 Jan to 12 Jun 2026 | 30 min, WET150 probes at 20, 50 and 100 cm, arrays A1 to A6 (two locations each): moisture, temperature, conductivity | Yes, fully | Open within the BIFoR team |
| Soil 2025 | whole of 2025 | as above plus CS655 (5 cm), Enviroscan profiles and 107 thermistors, arrays A1 to A9 | No (year before) | Open within the BIFoR team |
| SLA and LMA | July and August, 2015 to 2026 | oak and understorey, summarised by treatment and year, and by array over all years | No (2026 has the July round, after the images end) | Open within the BIFoR team |
| LAI from leaf litter | 2016 to 2023 | by array, treatment, species | No | Open within the BIFoR team |
| Green leaves | 2015 to 2023 | sample level: SLA, LMA, some C, N and isotopes | No | Open within the BIFoR team |

**What this means, plainly.** There is no ground truth measured on the canopy inside the camera period (no chlorophyll, no phenology scores, no 2026 LAI). So the new data cannot calibrate the indices into absolute values. What it can do is still a lot:

1. The weather and soil data are **drivers** that line up day by day and half hour by half hour with the images.
2. The leaf-trait data are **ground truth about what elevated CO2 does to oak leaves at this site**, at treatment level.
3. The soil probes give an **independent signal of when the canopy starts using water**, per array.

## 2. First results

These come from the daily index table of the 7 December full run (`indices_daily.csv`; its camera medians match the dashboard data to within 0.0005) and the BIFoR files. The neural multimodal models are the only part still to run, on the GPU machine.

| Question | What the data says |
|---|---|
| Is the camera clock UTC? | **Yes.** The middle of each day's light window sits 1.9 min (camera 245) and 2.5 min (camera 246) from solar noon, with no jump after the clocks changed on 29 March (4.2 and 3.1 min). One pipeline assumption is now verified. |
| What drives the day-to-day noise in the indices? | **Cloud and air moisture, not sun angle.** Clearness (PAR against clear-sky PAR) and vapour pressure explain 34 to 57% of the day-to-day noise of the main indices on held-out weeks, and removing them cuts the noise by 26 to 52% (kNDVI, which barely moves, is the exception). Sun angle explains only 0.2 to 2.6% (the existing sun-angle stage). |
| Does removing that noise change the onset? | On the plain daily table, the WI_WBI onset moves from 4 and 5 May to 26 and 29 April, and the 90% interval narrows from about 18 to about 14 days. (The 7 May and 4 May headline dates come from the sun-angle-adjusted table.) |
| When did the trees start drawing water (soil, 20 cm)? | A2 23 Apr, A1 24 Apr, A3 and A6 4 May, A5 16 May, A4 17 May. The median is 4 May in both eCO2 and aCO2 arrays, so there is no treatment difference in timing. The camera GP onsets fall inside this range. |
| Was 2026 an early spring? | Fairly warm. The March to April mean was 9.0 C, second of 2021 to 2026 (2025: 9.2 C). Using the same warmth that matched the 4 May onset gives dates from 3 May (2024) to 31 May (2021) in the other years. |
| Was there a stress event? | Yes, 18 to 31 May 2026: soil moisture fell on every array, the weekly mean temperature reached 18.9 C and VPD peaked near 3 kPa with almost no rain. On camera 246, NDVI, NDRE and CIre sat below their trend in 95 to 100% of tiles. Camera 245 responded more weakly. This is exploratory, because leaves were still maturing then. |
| What does elevated CO2 do to oak leaves here (ground truth)? | **Oak SLA is 6.0% lower under eCO2** (14.3 against 15.2 m2/kg), lower in 9 of 10 years from 2017 to 2026 (bootstrap 90% interval -1.36 to -0.44 m2/kg). The eCO2 arrays also have higher LMA (71 to 86 against 65 to 70 g/m2): thicker, denser leaves. LAI shows no clear difference. Undisturbed and aCO2 arrays do not differ, so the towers themselves are not the cause. |
| Do drivers help forecasting? | With ridge models (no GPU needed), adding weather and soil raises WI_WBI skill over the spectral-only model by 0.36 to 0.48 at 1 and 7 days, with intervals above zero. Knowing the weather of the forecast days lifts NDVI, NDRE and CIre to a skill of 0.25 to 0.44 against persistence. For comparison, the 7 December baseline run gave medians of 0.06 to 0.15 for ridge and 0.13 to 0.19 for the LSTM. The neural models are still to run on the GPU. |

## 3. The work, ranked by value

Owners follow the current module split (M1 to M8), confirmed by the team.

| # | Workstream | Question it answers | Method | Output | Proposed owners | Rubric link |
|---|---|---|---|---|---|---|
| W1 | Site data ingest (new module M9) | Can the BIFoR files be joined to the camera tables reliably? | Read, clean and align in UTC; daily drivers (GDD, chilling, clearness, vapour, rain sums, day length); daily soil per array and depth; tidy trait tables | `drivers_*.csv`, `soil_*.csv`, `traits_*.csv` | Hasnain, Tahir | Requirements, feasibility |
| W2 | Verify assumptions | Are timestamps UTC? Are the weather labels interval middles? | Camera light window against solar noon; PAR centre against solar noon | `clock_check.csv` (done: UTC) | Hasnain, Tahir | Test strategy |
| W3 | Weather-adjusted indices (M10) | How much of the curve is sky, not canopy? | Season kept as a rolling median; residuals regressed on clearness and vapour; leave-one-week-out check | `indices_daily_wadj.csv`, `weather_adjust_summary.csv` | Mohid, Tahir | Design, feasibility |
| W4 | Phenology with drivers | Does onset agree with warmth and with soil water uptake? | GP onset on adjusted data; GDD at onset; hindcast for 2021 to 2025; soil drawdown onset per array (hinge model, bootstrap interval) | `thermal_time.csv`, `transpiration_onset.csv` | Mohid, Tahir | Results |
| W5 | Stress monitoring | Does the canopy show the late-May dry spell, and where? | Dry spells from soil and rain; per-tile anomaly against the pre-spell trend; lagged links to VPD, rain and soil with false-discovery control | `stress_spells.csv`, `stress_tiles.csv` (a stress map), `stress_links.csv` | Tahir, Hasnain | Results (the "stress" in the title) |
| W6 | Multimodal deep learning (M11) | Do weather and soil inputs break the tie between the LSTM and ridge? | Same protocol as the existing forecasting stage; spectral-only, early-fusion LSTM and late-fusion network with forecast-day weather; ablation by driver group; gains with bootstrap intervals | `multimodal_results_all.csv`, `multimodal_gain_all.csv` | Mohid, Tahir | MVS, design (the "multimodal" in the title) |
| W7 | Treatment ground truth (M12) | What does eCO2 do to leaves here, and should the camera see it? | Paired years from 2017 for SLA and LAI; LMA by array; expected spectral direction (thicker leaves) | `traits_effects.csv` | Hasnain, Mohid | Results |
| W8 | Camera contrast | Do the two camera views differ after leaf-out, beyond the before-leaf baseline? | Before/after contrast with weekly block bootstrap, soil difference reported beside it | `camera_contrast.csv` | Hasnain, Mohid | Results (stated as description) |
| W9 | Dashboard (M8) | Can others see drivers, adjusted curves and the stress map? | Five new pages: weather, soil and water use; dry-spell stress map; eCO2 vs aCO2 (leaf traits and camera contrast tabs); weather-adjusted indices; multimodal models | `public/data/*.json` | Mohid, Hasnain | Product |

**Camera to array mapping (confirmed):** 245 = A5 (aCO2), 246 = A6 (eCO2), so W8 compares one eCO2 array with one aCO2 array. It is reported as a description; the 3 against 3 array comparison comes from the leaf traits and soil.

## 4. Hypotheses with pass and fail rules

Written now so the results cannot be bent to fit later.

| ID | Hypothesis | Passes if | Fails if |
|---|---|---|---|
| H1 | Camera clocks are UTC | Midpoint within 15 min of solar noon and no jump at 29 March | Otherwise (**passed**) |
| H2 | Sky conditions are the main source of day-to-day noise | Held-out R2 of at least 0.3 for most of the 14 trusted indices | Below 0.1 for most |
| H3 | Camera onset matches canopy water uptake | Camera onset interval overlaps the range of soil onsets of the arrays | No overlap |
| H4 | Drivers improve forecasts | lstm_mm or fusion beats the spectral LSTM and ridge, with the bootstrap interval above zero, at 7 days for at least half the trusted indices | Interval includes zero for most |
| H5 | The canopy responds to the late-May dry spell | Water and chlorophyll indices fall below trend in at least 75% of tiles on a camera, after weather adjustment | Fewer than 60% of tiles |
| H6 | eCO2 oaks have lower SLA | Paired-year interval below zero | Interval includes zero (**passed: -1.36 to -0.44**) |

## 5. Pipeline order

The existing stages stay as they are. The new stage runs after `run_all.ps1` with one command, from the repository folder:

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\pipeline\canopy_bifor.ps1 -BiforDir "D:\# Mohid-FYP\BIFoR-data\Requested-datasets"
```

| Step | Command (inside the runner) | Input | Output |
|---|---|---|---|
| 1 | `bifor_data.py all` (ingest, clock-check, transpiration, weather-adjust, thermal-time, stress, traits, camera-contrast) | camera pipeline tables and the BIFoR folder | every table in section 3 |
| 2 | `ts_models.py gp` on `indices_daily_wadj.csv` (WI_WBI, NDRE) | adjusted table | `gp_onset_wadj_*.csv` (the original onset files are kept) |
| 3 | `bifor_data.py thermal-time` | all onset files | `thermal_time.csv` with the new onsets |
| 4 | `multimodal.py all --data auto` | sun-angle-adjusted table plus drivers | `multimodal_results_all.csv`, `multimodal_gain_all.csv` |
| 5 | `multimodal.py all --data wadj --tag wadj` | weather-adjusted table | `multimodal_wadj_*` |
| 6 | `bifor_data.py dashboard` | results | `public/data/bifor_*.json` (seven files, all results) |
| 7 | `npm run build` | site code and data | the dashboard in `dist\` with the new pages |

Run time: steps 1 to 3 take about 2 minutes on a laptop. Step 4 is the long one, roughly 3 times the existing LSTM stage because it trains three networks per index; `-SkipDeep` runs the ridge models only.

## 6. Order of work (all before the mid defence)

| Step | Work | Status | Deliverable |
|---|---|---|---|
| 1 | Code for W1 to W9: `bifor_data.py`, `multimodal.py`, `canopy_bifor.ps1`, seven dashboard pages, tests UT-20 to UT-30 and ST-44 to ST-52 | Done | Code in the repository |
| 2 | Run `canopy_bifor.ps1` on the GPU machine so the neural models train (everything else already ran on the 7 December tables) | To do | Neural model results in the dashboard |
| 3 | Check H1 to H6 once the neural models have run (H4); the rest are already checked | Partly done | Hypothesis table for the documents |
| 4 | Review the five pages, deploy to GitHub Pages | To do | Live site |
| 5 | Update SRS, SDS, test plan, verification and module documents, and the deck | To do | Updated mid defence documents |

## 7. Limits we state up front

| Limit | How we handle it |
|---|---|
| No in-window canopy ground truth | Validate with physics (warmth, water uptake) and with trait direction; keep index values labelled as relative |
| One season of images | Hindcasts for 2021 to 2025 are labelled as model estimates, not observations |
| One array per camera | The camera contrast is a description with intervals, not a treatment test; the soil and trait data carry the treatment comparison (3 against 3 arrays) |
| Trait summaries are treatment means by year | Pairing by year is reported with that caveat; arrays are the true replicates |
| Soil probe readings shift slightly with soil temperature | The 20 cm probe is the headline; 2025 fits that hit the window edge are flagged and not used |
| "Future weather" in the forecast models is the observed weather | Reported as an upper bound (a perfect forecast) next to the past-only model |
| Late May is also leaf maturation | Stress anomalies are measured against the pre-spell trend and reported with the share of tiles, not as a diagnosis |

## 8. Data handling

- The soil, LAI, SLA/LMA and green-leaf files are marked "Open within the BIFoR team" (weather is "Open"). The team decided to show the results built on them in the dashboard; the raw files stay out of the repository. `canopy_bifor.ps1 -WeatherOnly` builds a version without them if BIFoR asks.
- The 2025 soil file is 158 MB, above GitHub's 100 MB file limit. Keep the data folder outside the repository (the `.gitignore` covers `BIFoR-data/` and `Requested-datasets/`).
- Credit the contributors listed in each contributors table in the final report.

## 9. What changes in the documents later

| Document | Changes |
|---|---|
| SRS | New data sources and constraints (access levels); new functional requirements for ingest, adjustment, soil onset, stress map, multimodal models; H1 to H6 as acceptance criteria |
| SDS | Modules M9 to M12, their data model and sequence; the fusion network design |
| Test plan | UT-20 to UT-30 (written and passing); new system tests for the runner and the dashboard panels |
| Verification | Clock and label checks moved from "assumed" to "verified" |
| Modules | Code, owners and results for M9 to M12 |
