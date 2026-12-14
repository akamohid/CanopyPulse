# start_dashboard.ps1 - open the dashboard on this PC for development or a demo.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\start_dashboard.ps1
#
# Installs the Node packages the first time (needs internet once), then runs "npm run dev":
# the site rebuilds on every change and is served on http://localhost:5173. Press Ctrl+C to stop.
# The data it shows is in public\data (already filled; run_all.ps1 and pipeline\canopy_bifor.ps1 refresh it).
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "Node.js is not installed. Install the LTS from https://nodejs.org (or: winget install OpenJS.NodeJS.LTS), then run this again." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot "node_modules"))) {
    Write-Host "Installing packages (first time only)..." -ForegroundColor Cyan
    npm install --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Write-Host "Starting the dashboard on http://localhost:5173 (Ctrl+C to stop)" -ForegroundColor Green
npm run dev
