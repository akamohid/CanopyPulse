# canopy_all_indices.ps1 - runs every analysis stage for ALL index columns (not only the 14 "trusted" ones),
# including the LSTM runs that need PyTorch (GPU if it works, else CPU), then zips the results.
#
#   powershell -ExecutionPolicy Bypass -File ".\pipeline\canopy_all_indices.ps1" -OutDir "D:\# Mohid-FYP\canopy"
#
# Needs in -OutDir (from the earlier canopy_go / canopy_deep runs): spectra_all.csv, indices_daily.csv, band_map.json, tile_qc.csv
# and the .venv created by canopy_setup.ps1. Uses the Python scripts that sit next to this file (the repository's pipeline/ folder).
# Takes a few hours on a GTX 1080 Ti, mostly the three LSTM passes (daily, dense, no-spread) over 36 indices. A failing index is skipped, not fatal. Safe to re-run.

param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [int]$Seeds = 3,
    [switch]$SkipLstm,
    [string]$Python = ""     # optional: python.exe to use (default: <OutDir>\.venv)
)
$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$Log = Join-Path $OutDir ("canopy_all_indices_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
$transcribing = $false

function Step([string]$Title, [scriptblock]$Do) {
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Do
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed (exit code " + $LASTEXITCODE + ")") }
}
function Try-Step([string]$Title, [scriptblock]$Do, [string]$Done = "") {
    if ($Done -and (Test-Path -LiteralPath $Done)) { Write-Host ($Title + "  (already done, kept)") -ForegroundColor DarkGray; return }
    try { Step $Title $Do } catch { Write-Host ("  skipped: " + $_) -ForegroundColor Yellow }
}

try {
    if (-not (Test-Path -LiteralPath $OutDir)) { throw "Project folder not found: $OutDir" }
    Set-Location -LiteralPath $OutDir
    Start-Transcript -Path $Log | Out-Null; $transcribing = $true

    $Py = if ([string]::IsNullOrWhiteSpace($Python)) { Join-Path $OutDir ".venv\Scripts\python.exe" } else { $Python }
    if (-not (Test-Path -LiteralPath $Py)) { throw "Python not found: $Py (run canopy_setup.ps1 or pass -Python)." }
    foreach ($f in @("spectra_all.csv", "indices_daily.csv", "band_map.json", "tile_qc.csv")) {
        if (-not (Test-Path -LiteralPath (Join-Path $OutDir $f))) { throw "Missing in the project folder: $f" }
    }
    $Daily = Join-Path $OutDir "indices_daily.csv"
    $Adj = Join-Path $OutDir "indices_daily_adj.csv"
    $Ts = Join-Path $Here "ts_models.py"

    # every index column in indices_daily.csv (36)
    $meta = @("camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "brightness")
    $all = @((Get-Content -LiteralPath $Daily -TotalCount 1).Split(",") | Where-Object { $meta -notcontains $_ })
    Write-Host ("`n" + $all.Count + " index columns: " + ($all -join ", "))

    # ---- 1-3: CPU stages (minutes)
    Step "[1] Sun-angle adjustment for all indices (intraday_ts.py)" { & $Py (Join-Path $Here "intraday_ts.py") --spectra (Join-Path $OutDir "spectra_all.csv") --outdir $OutDir --indices-list @all --no-plot }
    Step "[2a] Factor model, raw daily table" { & $Py (Join-Path $Here "advanced_ts.py") run $Daily --indices-list @all --outdir $OutDir --tag raw --no-plot }
    Step "[2b] Factor model, sun-angle-adjusted table" { & $Py (Join-Path $Here "advanced_ts.py") run $Adj --indices-list @all --outdir $OutDir --tag adj --no-plot }
    Step "[3] Tile phenology (change point) for all indices" { & $Py (Join-Path $Here "canopy_pipeline.py") phenology $Daily --indices-list @all --out (Join-Path $OutDir "tile_phenology.csv") --figdir (Join-Path $OutDir "phenology_figures") }
    foreach ($ix in $all) {
        Try-Step ("[4a] Gaussian-process onset, " + $ix) { & $Py $Ts gp $Adj --index $ix --outdir $OutDir }
        Try-Step ("[4b] Rolling-origin comparison, classical models, " + $ix) { & $Py $Ts eval $Adj --index $ix --no-lstm --outdir $OutDir }
    }

    if ($SkipLstm) { Write-Host "`n-SkipLstm given: LSTM stages skipped." -ForegroundColor Yellow }
    else {
        # ---- which device? (a real calculation, not just is_available)
        $ErrorActionPreference = "Continue"
        & $Py -c "import torch" 2>&1 | Out-Null; $importExit = $LASTEXITCODE
        $o2 = & $Py -c "import torch; x=torch.randn(800,800,device='cuda'); print(torch.cuda.get_device_name(0), float((x@x).sum()))" 2>&1; $gpuExit = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($importExit -ne 0) { throw "PyTorch is not installed in .venv. GPU (GTX 1080 Ti): .venv\Scripts\pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126" }
        if ($gpuExit -eq 0) { $Device = "cuda"; Write-Host ("GPU: " + ($o2 | Out-String)) -ForegroundColor Green } else { $Device = "cpu"; Write-Host "GPU not usable - using the CPU (slower)." -ForegroundColor Yellow }

        $dense = Join-Path $OutDir "lstm_dense"; $nosp = Join-Path $OutDir "lstm_nospread"; $evl = Join-Path $OutDir "eval_lstm"; $dly = Join-Path $OutDir "lstm_daily"
        foreach ($d in @($dense, $nosp, $evl, $dly)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
        foreach ($ix in $all) {
            $plot = @(); if (@("NDRE", "WI_WBI") -notcontains $ix) { $plot = @("--no-plot") }   # training curves for two indices
            Try-Step ("[5a] LSTM on daily medians (no adjustment, no spread), " + $ix) { & $Py $Ts lstm $Daily --index $ix --device $Device --seeds $Seeds --outdir $dly --no-plot } (Join-Path $dly ("lstm_results_" + $ix + ".csv"))
            Try-Step ("[5b] LSTM dense (adjusted + within-day spread), " + $ix) { & $Py $Ts lstm $Adj --index $ix --device $Device --seeds $Seeds --outdir $dense @plot } (Join-Path $dense ("lstm_results_" + $ix + ".csv"))
            Try-Step ("[6] LSTM ablation (no spread), " + $ix) { & $Py $Ts lstm $Adj --index $ix --device $Device --seeds $Seeds --outdir $nosp --no-plot --no-spread } (Join-Path $nosp ("lstm_results_" + $ix + ".csv"))
            Try-Step ("[7] Rolling-origin comparison incl. LSTM, " + $ix) { & $Py $Ts eval $Adj --index $ix --device $Device --outdir $evl } (Join-Path $evl ("forecast_eval_" + $ix + ".csv"))
        }
    }

    # ---- zip the (small) results to share or to feed the dashboard
    Stop-Transcript | Out-Null; $transcribing = $false
    $Zip = Join-Path $OutDir "all_indices_share.zip"
    $files = @(Get-ChildItem -LiteralPath $OutDir -File | Where-Object { $_.Name -match '^(indices_daily_adj|elevation_(summary|response)|factor_summary_(raw|adj)|tile_factor_zones_(raw|adj)|tile_phenology.*|gp_onset_.*|forecast_eval_.*)\.csv$' -or $_.Name -eq (Split-Path $Log -Leaf) })
    foreach ($d in @("lstm_daily", "lstm_dense", "lstm_nospread", "eval_lstm")) { $p = Join-Path $OutDir $d; if (Test-Path -LiteralPath $p) { $files += Get-Item -LiteralPath $p } }
    Compress-Archive -LiteralPath $files.FullName -DestinationPath $Zip -Force
    Write-Host ("`nFinished. Results: " + $Zip) -ForegroundColor Green
}
catch {
    Write-Host ("`nERROR: " + $_) -ForegroundColor Red
    if ($transcribing) { Stop-Transcript | Out-Null }
    exit 1
}
