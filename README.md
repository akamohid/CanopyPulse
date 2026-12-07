# CanopyPulse

**Multimodal Deep Learning for Hyperspectral Canopy Stress Monitoring at BIFoR FACE**

This is my final-year project: a processing pipeline and a web dashboard for the images taken by two fixed 25-band
hyperspectral cameras (IDs 245 and 246, 665 to 975 nm) above the oak canopy of the BIFoR free-air CO₂ enrichment
experiment, from 1 January to 3 June 2026. That is 38,997 image files in total.

The dashboard is a static website built with React and D3. It reads pre-computed JSON files, so it needs no server
or database and can be hosted for free on GitHub Pages. The project title shown on the site is set in
`src/lib/project.ts`.

## What the dashboard shows

| # | Section | Contents |
|---|---|---|
| 01 | Overview | Main result (spring onset of the water index), the dataset in numbers, what is done and what is still open, pipeline stages |
| 02 | Experiment & sensor | FACE layout (schematic), camera details and assumptions, which bands each index uses, canopy tiles over a camera frame |
| 03 | Data & quality | Frames per month by class, a daily coverage calendar, first and last light, camera movement, the 8-bit test |
| 04 | Spectral explorer | Frame viewer with click-to-sample spectra, change in spectral shape through the season, monthly shapes, brightness |
| 05 | Vegetation indices | All 36 indices, searchable and grouped by use and reliability, with formula, literature form and season curves (raw or sun-angle adjusted) |
| 06 | Spatial & phenology | Tile map you can play through the season, single-tile view, shared factor model, zones, Moran's I, onset dates by method, per-tile onset |
| 07 | Illumination | Response to sun elevation, how the adjustment changes the spring rise, within-day R², noise removed |
| 08 | Forecasting | The three LSTM runs, skill by index and horizon, LSTM against ridge, skill by start date, the ablation, a comparison of all models |
| 09 | Literature & ground truth | The study library with links, ground-truth requests, and each pipeline stage set against the methods in the literature (from the project literature review) |
| 10 | Methods & data | Pipeline steps, limitations, how to reproduce, the data manifest, and a panel to plot your own CSV |

Hover any chart for exact values, switch it to a table, or download it as CSV. Time series zoom when you drag across
them (double-click resets). The selected index and other choices are kept in the address, so a view can be shared as
a link. There are light, dark and system themes, the sidebar folds down to icons, and the layout works on a phone.

Every analysis covers all 36 index columns. The indices are grouped as trusted (14), use with care (13) and
unreliable (9). The unreliable ones have denominators that become unstable without calibration, so they are shown
and marked but should not be interpreted.

### Where the numbers come from

Each chart has a small label:

| Label | Meaning |
|---|---|
| **Pipeline result** | Computed by the pipeline from the full January to June 2026 dataset |
| **Example frame** | One raw frame from the dataset, shown as recorded. Used only in the frame viewer and as the picture behind the tile maps |
| **Reference** | Taken from the project documents and literature tables |
| **Illustrative** | A schematic. It carries no data |

Index values are relative to each tile's own level between 15 March and 15 April, because there are no calibration
frames yet. The tiles are not yet matched to the experimental patches, so the dashboard makes no claim about a CO₂
treatment effect.

## Running everything (Windows)

Open PowerShell in this folder and run the line from `run.txt`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_all.ps1 -DataDir "D:\# Mohid-FYP\Dataset" -Fresh
```

`-DataDir` is the folder that contains `Dataset 245` and `Dataset 246`. The script then:

1. checks that the dataset folders are there;
2. finds Python (or installs 3.12), creates `.venv`, installs the packages in `pipeline\requirements.txt` and
   PyTorch (the CUDA build if there is an NVIDIA card, otherwise the CPU build);
3. runs the pipeline on every image: inventory and quality checks, the 8-bit check, daily summary, camera movement,
   canopy tiles, tile spectra, tile QC and the 36 indices (`pipeline\canopy_run_all.ps1`);
4. runs every analysis for all 36 indices: sun-angle adjustment, factor model, tile phenology, Gaussian-process
   onset, the model comparison and the three LSTM runs (`pipeline\canopy_all_indices.ps1`);
5. writes the dashboard data into `public\data` (`tools\prepare_data.py`);
6. finds Node.js (or installs the LTS), then runs `npm install` and `npm run build`, which puts the site in `dist\`.

Results go to `analysis-output\`, which is not committed. With `-Fresh` every step starts from scratch: the old
results folder is renamed to `analysis-output_previous_<time>` and `.venv`, `node_modules`, `dist` and the dashboard
data are rebuilt. Without `-Fresh` the script picks up where it stopped, so if a run is interrupted, start it again
without that switch. Other switches: `-SkipLstm` leaves out the LSTM runs, `-Workers 6` uses more CPU workers and
`-OutDir` sends the results somewhere else. Reading all the images and training the LSTMs takes several hours.

When it has finished, `npm run preview` serves the site at http://localhost:4173/.

The documents the index catalogue, literature pages and ground-truth tracker are read from (including the literature review, `CanopyPulse_Literature_Review.docx`) are in `reference-docs\`.
That folder is listed in `.gitignore`, so it is not published unless you remove that line.

## Working on the dashboard only

You need Node.js 20 or newer.

```bash
npm install
npm run dev          # http://localhost:5173, rebuilds when you save
npm run build        # production build into dist/
npm run preview      # serve dist/ at http://localhost:4173/
npm run typecheck    # optional TypeScript check
```

`node scripts/serve.mjs dist 4173 /canopypulse-dashboard/` serves the build under a sub-path, the way GitHub Pages
does for a project site.

## Publishing on GitHub Pages

`.github/workflows/deploy.yml` builds the site and publishes it on every push to `main`.

1. Create an empty repository on GitHub and push this folder:
   ```bash
   git remote add origin https://github.com/<user>/<repo>.git
   git push -u origin main
   ```
2. In the repository, open **Settings**, then **Pages**, and under **Build and deployment** set **Source** to
   **GitHub Actions**.
3. The **Actions** tab shows the deploy run. When it is green the site is at `https://<user>.github.io/<repo>/`.
   You can run it again by hand from the same tab.

No base-path setting is needed. All asset and data links are relative and the pages use `#` addresses
(`#/indices?k=NDRE`), so the same build works under any repository name, at a domain root or on a custom domain.
`dist/.nojekyll` stops GitHub from running Jekyll on the files, and `dist/404.html` is a copy of the app.

## The data in `public/data`

The bundled data come from a complete `run_all.ps1 -Fresh` run on 7 December 2026: every image from 1 January to
3 June 2026 and every analysis for all 36 indices, including the three LSTM runs on the GPU.

To rebuild only the dashboard data from an existing results folder:

```bash
python tools/prepare_data.py --analysis analysis-output --prev-lstm analysis-output/lstm_daily \
  --dense-lstm analysis-output/lstm_dense --ablation analysis-output/lstm_nospread \
  --eval-dirs analysis-output/eval_lstm --docs reference-docs --frames-from "<dataset folder>"
npm run build
```

Everything except `--analysis` is optional; missing folders are skipped. `--skip-factor` leaves out the slowest step
(the factor-model curves). Each JSON file has the same shape:

```json
{ "provenance": "result", "source": "indices_daily.csv", "note": "...", "generated": "2026-12-03T07:00Z", "data": ... }
```

## Tests

The `tests/` folder holds the automated checks. None of them needs the image dataset.

```
python -m pytest tests -v                          # 43 unit and data checks, under 2 seconds
npm run build
node scripts/serve.mjs dist 4173 /canopypulse-dashboard/
python tests/e2e/dashboard_ui_check.py             # 42 clicks through the built dashboard
```

`tests/README.md` lists what each test covers, and `docs/test-evidence/` keeps the latest outputs.

## Adding things

* **A dataset:** write it in `tools/prepare_data.py` with `write(out, "name.json", obj, provenance, source, note)`
  and read it in a page with `useData<T>("name.json")` or `useAll({...})`.
* **A chart:** the components in `src/charts/` take plain arrays: `LineChart`, `XYChart`, `BarChart`,
  `CalendarHeatmap`, `Heatmap`, `Matrix`, `DotPlot` and `TileMap`. Put one inside `<Frame title prov source table={{ rows }}>`
  and it gets a title, a source label, a table view and a CSV download.
* **A page:** add a file in `src/pages/` and one line to `ROUTES` in `src/App.tsx`.
* **Your own index table:** on Methods & data, *Plot your own table* opens an `indices_daily.csv` style file in the
  browser (nothing is uploaded) and plots it.

## Folder layout

```
run_all.ps1, run.txt           one-command run from the raw images to the built site
pipeline/                      the analysis pipeline (Python) and its PowerShell runners
tools/prepare_data.py          turns the pipeline results into public/data
reference-docs/                project documents read by prepare_data.py (not committed)
src/                           the dashboard: App.tsx, pages/, charts/, components/, lib/, styles/
public/data/                   dashboard data and manifest
public/sample/                 four example frames from the dataset
public/img/                    camera frames for the tile-map backgrounds
scripts/                       build and preview scripts
.github/workflows/deploy.yml   GitHub Pages deployment
docs/                          project status, FYP-I documents (docs/fyp-i) and test evidence
```

## Design

* Typeface: Source Sans 3, self-hosted (SIL Open Font License, see `public/fonts/OFL.txt`).
* Colours: a leaf-green accent on sage backgrounds. Magnitude scales run from light to dark green, signed scales from
  brown through grey to green (green means above the scene or better than persistence).
* Camera 245 is always blue and camera 246 always orange; the LSTM is violet and ridge regression aqua. These colours
  were checked for colour-blind separation and contrast in both themes, and legends, labels and marker shapes carry
  the same information.
* Keyboard users get a skip link, visible focus and focus on the page heading after navigation; Esc closes the mobile
  menu. Motion is kept small and switches off when the system asks for reduced motion.

## Limitations

* No calibration frames, so the indices show relative trends; nine of them are marked unreliable.
* Tiles are image regions, not trees or patches. A treatment comparison has to wait for the patch labels.
* One season of data, so the forecasting results are a comparison of methods rather than a forecasting tool.
* The band map (B00 = 665 nm to B24 = 975 nm) and the UTC timestamps are inferred and still need confirming.

## Licence

Code: MIT (see `LICENSE`). Font: SIL Open Font License 1.1. The data and figures belong to the CanopyPulse project
and the BIFoR FACE facility; please ask before reusing them.
