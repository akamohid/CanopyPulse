# canopy_setup.ps1 - one-time setup on a new PC (safe to run again).
#   powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_setup.ps1"
# Creates the Python virtual environment in the project folder, installs the packages, checks the files and the data.

param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [string]$DataDir = "D:\# Mohid-FYP\Dataset"
)
$ErrorActionPreference = "Stop"

try {
    if (-not (Test-Path -LiteralPath $OutDir)) { throw "Project folder not found: $OutDir" }
    Set-Location -LiteralPath $OutDir

    Write-Host "`n[1/5] Python..." -ForegroundColor Cyan
    $ok = $false
    try {
        $v = & python --version 2>&1
        if (($LASTEXITCODE -eq 0) -and ("$v" -match "Python 3")) { $ok = $true; Write-Host $v }
    } catch { $ok = $false }
    if (-not $ok) {
        Write-Host "Python not found. Installing Python 3.12 with winget..." -ForegroundColor Yellow
        winget install -e --id Python.Python.3.12
        throw "Python was installed. CLOSE this window, open a NEW PowerShell, and run this script again."
    }

    Write-Host "`n[2/5] Virtual environment (.venv)..." -ForegroundColor Cyan
    $VenvPython = Join-Path $OutDir ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $VenvPython)) { & python -m venv (Join-Path $OutDir ".venv") }
    if (-not (Test-Path -LiteralPath $VenvPython)) { throw "Could not create the virtual environment." }

    Write-Host "`n[3/5] Installing packages (a few minutes the first time)..." -ForegroundColor Cyan
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install numpy pandas opencv-python scipy tifffile matplotlib scikit-learn
    if ($LASTEXITCODE -ne 0) { throw "pip install failed - check your internet connection and try again." }

    Write-Host "`n[4/5] Checking the packages import..." -ForegroundColor Cyan
    & $VenvPython -c "import numpy, pandas, cv2, scipy, tifffile, matplotlib, sklearn; print('all packages import OK')"
    if ($LASTEXITCODE -ne 0) { throw "A package failed to import." }

    Write-Host "`n[5/5] Checking project files and data..." -ForegroundColor Cyan
    foreach ($f in @("canopy_pipeline.py", "canopy_run_all.ps1")) {
        if (Test-Path -LiteralPath (Join-Path $OutDir $f)) { Write-Host ("found   " + $f) }
        else { Write-Host ("MISSING " + $f + "  (copy it into " + $OutDir + ")") -ForegroundColor Red }
    }
    foreach ($cam in @("245", "246")) {
        $root = Join-Path $DataDir ("Dataset " + $cam + "\2026")
        if (Test-Path -LiteralPath $root) {
            $n = (Get-ChildItem -LiteralPath $root -Recurse -File | Measure-Object).Count
            Write-Host ("Camera " + $cam + ": " + $n + " files under " + $root)
        }
        else { Write-Host ("NOT FOUND: " + $root) -ForegroundColor Red }
    }
    Write-Host "`nSetup finished. Next: canopy_run_all.ps1 -Fresh" -ForegroundColor Green
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    exit 1
}
