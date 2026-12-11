# canopy_bifor.ps1 - BIFoR stage: ground truth (leaf traits), weather and soil data joined to the camera results,
# then the multimodal forecasting models. Run it from the repository folder after run_all.ps1:
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\pipeline\canopy_bifor.ps1 -BiforDir "D:\# Mohid-FYP\BIFoR-data\Requested-datasets"
#
# Camera 245 faces array A5 (aCO2) and camera 246 faces A6 (eCO2); -Map overrides that if it ever changes.
#
# Needs: the camera pipeline results in -OutDir (default .\analysis-output: daily_summary.csv, indices_daily*.csv,
#        gp_onset_*.csv), the .venv made by run_all.ps1, and the BIFoR "Requested-datasets" folder in -BiforDir.
#        Keep the BIFoR folder OUTSIDE the repository (access rules and file size, see docs\BIFOR_DATA_PLAN.md).
#   -SiteDir     where the dashboard JSON goes (default .\public\data)
#   -SkipDeep    ridge models only (no PyTorch needed)
#   -Ablate      also retrain the neural models with each driver group left out (about 3x longer)
#   -WeatherOnly dashboard without the results built on BIFoR's team-only data (soil, leaf traits)
#   -NoBuild     do not rebuild the dashboard at the end
param(
    [string]$OutDir = "",
    [string]$BiforDir = "D:\# Mohid-FYP\BIFoR-data\Requested-datasets",
    [string]$SiteDir = "",
    [string[]]$Map = @(),
    [switch]$SkipDeep,
    [switch]$Ablate,
    [switch]$WeatherOnly,
    [switch]$NoBuild
)
$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$Root = Split-Path -Parent $Here
if ([string]::IsNullOrWhiteSpace($OutDir)) { $OutDir = Join-Path $Root "analysis-output" }
if ([string]::IsNullOrWhiteSpace($SiteDir)) { $SiteDir = Join-Path $Root "public\data" }
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py)) { $Py = Join-Path $OutDir ".venv\Scripts\python.exe" }
if (-not (Test-Path -LiteralPath $Py)) { $Py = "python" }
$Log = Join-Path $OutDir ("canopy_bifor_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")

function Step([string]$Title, [scriptblock]$Do) {
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Do
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed (exit code " + $LASTEXITCODE + ")") }
}

try {
    foreach ($p in @($OutDir, $BiforDir)) { if (-not (Test-Path -LiteralPath $p)) { throw "Folder not found: $p" } }
    Start-Transcript -Path $Log | Out-Null
    $BD = Join-Path $Here "bifor_data.py"
    $MM = Join-Path $Here "multimodal.py"
    $TS = Join-Path $Here "ts_models.py"

    Step "[1/7] BIFoR data: ingest, clock check, soil onset, weather adjustment, thermal time, stress, traits" {
        $args_ = @($BD, "all", "--bifor-dir", $BiforDir, "--outdir", $OutDir)
        if ($Map.Count -eq 2) { $args_ += @("--map") + $Map }
        & $Py @args_
    }
    Step "[2/7] Onset dates again on the weather-adjusted table (WI_WBI, NDRE)" {
        foreach ($k in @("WI_WBI", "NDRE")) {
            $orig = Join-Path $OutDir "gp_onset_$k.csv"; $keep = Join-Path $OutDir "gp_onset_$k.fypi.bak"
            if ((Test-Path -LiteralPath $orig) -and -not (Test-Path -LiteralPath $keep)) { Copy-Item -LiteralPath $orig -Destination $keep }
            & $Py $TS gp (Join-Path $OutDir "indices_daily_wadj.csv") --index $k --outdir $OutDir
            if ($LASTEXITCODE -ne 0) { return }
            Move-Item -LiteralPath $orig -Destination (Join-Path $OutDir "gp_onset_wadj_$k.csv") -Force
            Move-Item -LiteralPath (Join-Path $OutDir "gp_trend_$k.png") -Destination (Join-Path $OutDir "gp_trend_wadj_$k.png") -Force
            if (Test-Path -LiteralPath $keep) { Copy-Item -LiteralPath $keep -Destination $orig -Force }
        }
    }
    Step "[3/7] Thermal time with the new onset dates" { & $Py $BD thermal-time --outdir $OutDir }
    $deep = @(); if ($SkipDeep) { $deep = @("--no-deep") }
    $abl = @(); if ($Ablate) { $abl = @("--ablate") }
    Step "[4/7] Multimodal models, sun-angle-adjusted table (the model sees the weather itself)" {
        & $Py $MM all --outdir $OutDir --data auto @deep @abl
    }
    Step "[5/7] Multimodal models, weather-adjusted table (what is left once the sky is taken out)" {
        & $Py $MM all --outdir $OutDir --data wadj --tag wadj @deep
    }
    Step "[6/7] Dashboard data" {
        $dargs = @($BD, "dashboard", "--outdir", $OutDir, "--site-dir", $SiteDir)
        if ($Map.Count -eq 2) { $dargs += @("--map") + $Map }
        if ($WeatherOnly) { $dargs += "--weather-only" }
        & $Py @dargs
    }
    if (-not $NoBuild -and (Get-Command npm -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath (Join-Path $Root "node_modules"))) {
        Step "[7/7] Rebuild the dashboard" { Push-Location $Root; try { npm run build } finally { Pop-Location } }
        Write-Host "Preview: npm run preview, then open http://localhost:4173/" -ForegroundColor Green
    } else {
        Write-Host "`n[7/7] Dashboard build skipped (run 'npm run build' in $Root when ready)"
    }
    Write-Host "`nDone. Log: $Log" -ForegroundColor Green
}
catch {
    Write-Host ("`nSTOPPED: " + $_.Exception.Message) -ForegroundColor Red
    Write-Host "Log: $Log"
    exit 1
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
