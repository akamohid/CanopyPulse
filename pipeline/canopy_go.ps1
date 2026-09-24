# canopy_go.ps1 - ONE command for everything:
#   setup (Python, .venv, packages) -> full pipeline from the raw images -> dashboard -> time-series models
#
#   powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_go.ps1"
#
# Safe to run again: if earlier results exist it RESUMES where it stopped (nothing is redone).
#   -Fresh        move earlier results to a _previous_<time> folder and redo everything from the raw images
#   -SkipModels   skip the Gaussian-process / forecast step
#   -SkipDeep     skip the dense frame-level stage (sun-angle correction + factor model)
#   -SkipLstm     skip the LSTM stage (needs PyTorch)
#   -Workers 6    CPU workers (default 4)
# Needs: the files from the list below in the project folder, the Dataset folders, internet on the first run.
#   canopy_pipeline.py  canopy_run_all.ps1  build_dashboard.py  ts_models.py  canopy_go.ps1

param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [string]$DataDir = "D:\# Mohid-FYP\Dataset",
    [int]$Workers = 4,
    [switch]$Fresh,
    [switch]$SkipModels,
    [switch]$SkipDeep,
    [switch]$SkipLstm
)
$ErrorActionPreference = "Stop"
$Log = Join-Path $OutDir ("canopy_go_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")

function Test-Py([string]$exe) {
    try {
        $v = & $exe --version 2>&1
        return (($LASTEXITCODE -eq 0) -and ("$v" -match "Python 3\.(1[0-9]|[2-9][0-9])"))
    } catch { return $false }
}
function Find-Py {
    foreach ($c in @("python",
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"),
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
                     "C:\Program Files\Python312\python.exe")) {
        if (Test-Py $c) { return $c }
    }
    return ""
}
function Step([string]$Title, [scriptblock]$Do) {
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Do
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed (exit code " + $LASTEXITCODE + ")") }
}

try {
    if (-not (Test-Path -LiteralPath $OutDir)) { throw "Project folder not found: $OutDir" }
    Set-Location -LiteralPath $OutDir
    Start-Transcript -Path $Log | Out-Null

    # ---- 0. prerequisites on disk
    foreach ($f in @("canopy_pipeline.py", "canopy_run_all.ps1", "build_dashboard.py", "ts_models.py", "advanced_ts.py", "intraday_ts.py", "canopy_deep.ps1", "canopy_lstm.ps1")) {
        if (-not (Test-Path -LiteralPath (Join-Path $OutDir $f))) { throw "Missing file in the project folder: $f" }
    }
    foreach ($cam in @("245", "246")) {
        if (-not (Test-Path -LiteralPath (Join-Path $DataDir ("Dataset " + $cam + "\2026")))) {
            throw ("Dataset folder not found: " + (Join-Path $DataDir ("Dataset " + $cam + "\2026")) + "  (use -DataDir to point at the folder that contains Dataset 245 and Dataset 246)")
        }
    }

    # ---- 1. Python
    Write-Host "`n[1/6] Python..." -ForegroundColor Cyan
    $Py = Find-Py
    if ($Py -eq "") {
        Write-Host "Python 3.10+ not found - installing Python 3.12 with winget..." -ForegroundColor Yellow
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
        $Py = Find-Py
        if ($Py -eq "") { throw "Python could not be found after installing. Install it from python.org (tick 'Add python.exe to PATH'), then run this command again." }
    }
    & $Py --version

    # ---- 2. virtual environment + packages
    Write-Host "`n[2/6] Virtual environment and packages..." -ForegroundColor Cyan
    $Venv = Join-Path $OutDir ".venv"
    $VPy = Join-Path $Venv "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $VPy)) { & $Py -m venv $Venv; if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." } }
    $ErrorActionPreference = "Continue"
    & $VPy -c "import numpy, pandas, cv2, scipy, tifffile, matplotlib, sklearn" *> $null
    $have = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($have -ne 0) {
        Write-Host "Installing packages (a few minutes, needs internet)..." -ForegroundColor Yellow
        & $VPy -m pip install --upgrade pip
        & $VPy -m pip install numpy pandas opencv-python scipy tifffile matplotlib scikit-learn
        if ($LASTEXITCODE -ne 0) { throw "pip install failed - check the internet connection and run this command again." }
    }
    else { Write-Host "All packages already installed." }

    # ---- 3. the pipeline (inventory ... spectra ... indices ... phenology)
    $runAll = Join-Path $OutDir "canopy_run_all.ps1"
    $runArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $runAll, "-OutDir", $OutDir, "-DataDir", $DataDir, "-Workers", $Workers)
    if ($Fresh) { $runArgs += "-Fresh" }
    Step "[3/6] Full pipeline (long step: reads every image; resumes automatically if interrupted)..." { & powershell @runArgs }

    # ---- 4. dashboard
    Step "[4/6] Interactive dashboard..." { & $VPy (Join-Path $OutDir "build_dashboard.py") $OutDir }

    # ---- 5. time-series models
    if ($SkipModels) { Write-Host "`n[5/6] Time-series models skipped (-SkipModels)." -ForegroundColor Yellow }
    else {
        $ind = Join-Path $OutDir "indices_daily.csv"
        Step "[5/6] Gaussian-process trend and onset (water index)..." { & $VPy (Join-Path $OutDir "ts_models.py") gp $ind --index WI_WBI --outdir $OutDir }
        Step "[5/6] Forecast comparison (NDRE)..."                   { & $VPy (Join-Path $OutDir "ts_models.py") eval $ind --index NDRE --outdir $OutDir }
    }

    # ---- 5b. dense frame-level stage, LSTM for all indices, final dashboard
    if ($SkipDeep) { Write-Host "`n[5b] Dense frame-level stage skipped (-SkipDeep)." -ForegroundColor Yellow }
    else { Step "[5b] Dense frame-level analysis (sun-angle correction, factor model)..." { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $OutDir "canopy_deep.ps1") -OutDir $OutDir } }
    if ($SkipLstm) { Write-Host "`n[5c] LSTM skipped (-SkipLstm)." -ForegroundColor Yellow }
    else {
        try { Step "[5c] LSTM for all indices (GPU if it works, else CPU)..." { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $OutDir "canopy_lstm.ps1") -OutDir $OutDir } }
        catch { Write-Host ("LSTM stage skipped: " + $_) -ForegroundColor Yellow }
    }
    Step "[5d] Final dashboard..." { & $VPy (Join-Path $OutDir "build_dashboard.py") $OutDir }

    # ---- 6. done
    Write-Host "`n[6/6] Finished." -ForegroundColor Green
    Write-Host "Results folder : $OutDir"
    Write-Host "Dashboard      : $(Join-Path $OutDir 'canopy_dashboard.html')"
    Write-Host "Key tables     : inventory_v2.csv, spectra_daily.csv, indices_daily.csv, tile_phenology.csv"
    Write-Host "Log            : $Log"
    Start-Process (Join-Path $OutDir "canopy_dashboard.html")
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    Write-Host "Fix the problem above and run the SAME command again - it resumes where it stopped."
    Write-Host "Log: $Log"
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}
try { Stop-Transcript | Out-Null } catch {}
