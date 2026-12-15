# update_index_images.ps1
# Refreshes the example frames used by the index images on the Spectral explorer page (14 frames, one winter frame
# per camera and a midday frame every two weeks from mid-March to early June), then rebuilds the dashboard.
# Needs the camera images and the analysis-output folder of a finished run. Takes about a minute.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\update_index_images.ps1 -DataDir "D:\# Mohid-FYP\Dataset"

param(
    [string]$DataDir = (Join-Path (Split-Path $PSScriptRoot -Parent) "Dataset"),
    [string]$OutDir = (Join-Path $PSScriptRoot "analysis-output")
)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py)) { throw "No .venv yet: run run_all.ps1 once first." }
if (-not (Test-Path -LiteralPath (Join-Path $DataDir "Dataset 245"))) { throw "Camera images not found under $DataDir (expected 'Dataset 245' and 'Dataset 246')." }
if (-not (Test-Path -LiteralPath (Join-Path $OutDir "spectra_daily.csv"))) { throw "No finished run in $OutDir (spectra_daily.csv missing)." }

Write-Host "Example frames and index reference..." -ForegroundColor Cyan
& $Py (Join-Path $Root "tools\prepare_data.py") --analysis $OutDir --frames-from $DataDir --frames-only
if ($LASTEXITCODE -ne 0) { throw "prepare_data.py failed" }

Push-Location $Root
try {
    if (-not (Test-Path -LiteralPath "node_modules")) { npm install }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
} finally { Pop-Location }
Write-Host "Done. Look at it with: npm run preview, then open http://localhost:4173/#/spectra" -ForegroundColor Green
