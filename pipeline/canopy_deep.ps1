# canopy_deep.ps1 - STEP 2 + upgraded STEP 1 in one command:
#   1) intraday_ts.py : frame-level sun-angle correction + richer daywise table (indices_daily_adj.csv)
#   2) advanced_ts.py : dynamic-factor model + spatial zones on the raw daily table AND on the sun-angle-adjusted table
#   3) zips everything to share
#   powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_deep.ps1"
# Needs in the project folder: spectra_all.csv, indices_daily.csv, band_map.json, tile_qc.csv, canopy_pipeline.py, intraday_ts.py, advanced_ts.py
# Optional: -Lat / -Lon = the exact site coordinates (defaults are approximate; sun elevation is insensitive to small errors).
param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [double]$Lat = 52.80,
    [double]$Lon = -2.30
)
$ErrorActionPreference = "Stop"
$Log = Join-Path $OutDir ("canopy_deep_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
$transcribing = $false
$Idx = @("WI_WBI", "NDRE", "NDVI", "CIre", "ND705", "VOG1", "RVI_SR", "EVI2", "RDVI", "Ctr2", "Ctr4", "Ctr5", "NIRv", "kNDVI")

function Step([string]$Title, [scriptblock]$Do) {
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Do
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed (exit code " + $LASTEXITCODE + ")") }
}

try {
    if (-not (Test-Path -LiteralPath $OutDir)) { throw "Project folder not found: $OutDir" }
    Set-Location -LiteralPath $OutDir
    Start-Transcript -Path $Log | Out-Null
    $transcribing = $true
    $Py = Join-Path $OutDir ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $Py)) { throw "No .venv found. Run canopy_go.ps1 or canopy_setup.ps1 first." }
    foreach ($f in @("spectra_all.csv", "indices_daily.csv", "band_map.json", "tile_qc.csv", "canopy_pipeline.py", "intraday_ts.py", "advanced_ts.py")) {
        if (-not (Test-Path -LiteralPath (Join-Path $OutDir $f))) { throw "Missing in the project folder: $f" }
    }

    Step "[1/3] Step 2: frame-level sun-angle correction and daywise tables..." { & $Py (Join-Path $OutDir "intraday_ts.py") --outdir $OutDir --lat $Lat --lon $Lon --indices-list @Idx }
    Step "[2/3] Step 1 on the RAW daily table (tag raw)..." { & $Py (Join-Path $OutDir "advanced_ts.py") run (Join-Path $OutDir "indices_daily.csv") --indices-list @Idx --outdir $OutDir --tag raw --no-plot }
    Step "[2/3] Step 1 on the SUN-ANGLE-ADJUSTED daywise table (tag adj)..." { & $Py (Join-Path $OutDir "advanced_ts.py") run (Join-Path $OutDir "indices_daily_adj.csv") --indices-list @Idx --outdir $OutDir --tag adj }

    Write-Host "`n[3/3] Zipping the results..." -ForegroundColor Cyan
    Stop-Transcript | Out-Null
    $transcribing = $false
    $Zip = Join-Path $OutDir "deep_share.zip"
    $logName = Split-Path $Log -Leaf
    $files = Get-ChildItem -LiteralPath $OutDir -File | Where-Object {
        $_.Name -like "elevation_*" -or $_.Name -like "factor_*_adj*" -or $_.Name -like "factor_summary_raw.csv" -or $_.Name -like "tile_factor_zones_*" -or $_.Name -eq "indices_daily_adj.csv" -or $_.Name -eq $logName
    }
    Compress-Archive -LiteralPath $files.FullName -DestinationPath $Zip -Force
    Write-Host ("`nFinished. Upload this file to the chat: " + $Zip) -ForegroundColor Green
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    Write-Host ("Copy this red message and the lines above it into the chat. Log: " + $Log)
    if ($transcribing) { try { Stop-Transcript | Out-Null } catch {} }
    exit 1
}
