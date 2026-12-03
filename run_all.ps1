# run_all.ps1 - ONE command from the raw images to the built dashboard.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\run_all.ps1 -DataDir "D:\# Mohid-FYP\Dataset"
#
# Run it from this folder (the one holding run_all.ps1, package.json, pipeline\ and tools\). It does, in order:
#   1  checks the dataset folders (Dataset 245\2026 and Dataset 246\2026 inside -DataDir)
#   2  Python 3.10+ (installs 3.12 with winget if missing), a virtual environment in .venv, all Python packages,
#      PyTorch (CUDA build if an NVIDIA GPU is present, otherwise the CPU build)
#   3  the full pipeline from the raw images: inventory + QC, 8-bit check, daily summary, camera shift, canopy tiles,
#      tile spectra, tile QC, the 36 vegetation indices                     (pipeline\canopy_run_all.ps1)
#   4  every analysis for ALL 36 indices: sun-angle adjustment, factor model, tile phenology, Gaussian-process onset,
#      rolling-origin forecast comparison, and the three LSTM runs              (pipeline\canopy_all_indices.ps1)
#   5  the dashboard data (tools\prepare_data.py -> public\data); with -BiforDir also the BIFoR stage
#      (weather, soil, leaf traits, multimodal models: pipeline\canopy_bifor.ps1)
#   6  Node.js (installs the LTS with winget if missing), npm install, npm run build -> dist\
#
#   -Fresh             EVERY step from scratch: the results folder is moved aside to <OutDir>_previous_<time>, and .venv,
#                      node_modules, dist and the generated dashboard data are deleted and rebuilt.
# Without -Fresh the run RESUMES: finished stages are kept, so after an interruption run the line again WITHOUT -Fresh.
#   -OutDir <folder>   where the analysis results go (default .\analysis-output). Point it at an earlier results
#                      folder (e.g. "D:\# Mohid-FYP\canopy") to reuse what is already there.
#   -SkipLstm          skip the LSTM runs (the longest part; everything else still runs)
#   -Workers 6         CPU workers for reading images (default 4)
#   -Seeds 3           LSTM seeds per model (default 3)
#   -BiforDir <folder> the BIFoR "Requested-datasets" folder (keep it outside this repository); adds the site-data pages
#   -Ablate            with -BiforDir: also retrain the multimodal models with each driver group left out

param(
    [string]$DataDir = "D:\# Mohid-FYP\Dataset",
    [string]$OutDir = "",
    [int]$Workers = 4,
    [int]$Seeds = 3,
    [switch]$Fresh,
    [switch]$SkipLstm,
    [string]$BiforDir = "",
    [switch]$Ablate
)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutDir)) { $OutDir = Join-Path $Root "analysis-output" }
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }   # relative paths are taken from this folder
$OutDir = [IO.Path]::GetFullPath($OutDir)

foreach ($cam in @("245", "246")) {      # check the dataset before anything is moved or deleted
    $d = Join-Path $DataDir ("Dataset " + $cam + "\2026")
    if (-not (Test-Path -LiteralPath $d)) { Write-Host ("Dataset folder not found: " + $d + "  (use -DataDir to point at the folder that holds 'Dataset 245' and 'Dataset 246')") -ForegroundColor Red; exit 1 }
}

if ($Fresh) {
    # ---- full fresh run: keep the old results as a backup, delete everything else that is generated
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    if ((Test-Path -LiteralPath $OutDir) -and (Get-ChildItem -LiteralPath $OutDir -Force | Select-Object -First 1)) {
        $bak = $OutDir.TrimEnd("\") + "_previous_" + $stamp
        Move-Item -LiteralPath $OutDir -Destination $bak
        Write-Host ("[Fresh] Earlier results moved to " + $bak + "  (delete it when you no longer need it)") -ForegroundColor Yellow
    }
    foreach ($d in @(".venv", "node_modules", "dist", "public\data", "public\sample")) {
        $p = Join-Path $Root $d
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force; Write-Host ("[Fresh] deleted " + $d) -ForegroundColor Yellow }
    }
    Get-ChildItem -LiteralPath (Join-Path $Root "public\img") -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like "scene_*.png" -or $_.Name -like "lstm_training_curves_*.png" } | Remove-Item -Force
    $lock = Join-Path $Root "package-lock.json"; if (Test-Path -LiteralPath $lock) { Remove-Item -LiteralPath $lock -Force }
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path
$Log = Join-Path $OutDir ("run_all_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
$transcribing = $false

function Step([string]$Title, [scriptblock]$Do) {
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Do
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed (exit code " + $LASTEXITCODE + ")") }
}
function Test-Py([string]$exe) {
    try { $v = & $exe --version 2>&1; return (($LASTEXITCODE -eq 0) -and ("$v" -match "Python 3\.(1[0-3])")) } catch { return $false }
}
function Find-Py {
    foreach ($c in @("python", "py",
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
                     (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"),
                     "C:\Program Files\Python312\python.exe")) {
        if (Test-Py $c) { return $c }
    }
    return ""
}
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }

try {
    Set-Location -LiteralPath $Root
    Start-Transcript -Path $Log | Out-Null; $transcribing = $true
    foreach ($f in @("package.json", "tools\prepare_data.py", "pipeline\canopy_pipeline.py", "pipeline\canopy_run_all.ps1", "pipeline\canopy_all_indices.ps1")) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $f))) { throw "Missing $f - run this script from the unzipped Canopy folder." }
    }

    # ---- 1. dataset
    Write-Host "`n[1/6] Dataset..." -ForegroundColor Cyan
    foreach ($cam in @("245", "246")) {
        $d = Join-Path $DataDir ("Dataset " + $cam + "\2026")
        if (-not (Test-Path -LiteralPath $d)) { throw "Dataset folder not found: $d  (use -DataDir to point at the folder that holds 'Dataset 245' and 'Dataset 246')" }
    }
    Write-Host "  $DataDir"
    Write-Host "  results -> $OutDir"

    # ---- 2. Python, .venv, packages
    Write-Host "`n[2/6] Python, virtual environment and packages..." -ForegroundColor Cyan
    $Py = Find-Py
    if ($Py -eq "") {
        Write-Host "  Python 3.10-3.13 not found - installing Python 3.12 with winget..." -ForegroundColor Yellow
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
        Refresh-Path; $Py = Find-Py
        if ($Py -eq "") { throw "Python not found after installing. Install Python 3.12 from python.org (tick 'Add python.exe to PATH') and run again." }
    }
    & $Py --version
    $Venv = Join-Path $Root ".venv"; $VPy = Join-Path $Venv "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $VPy)) { Step "  creating .venv" { & $Py -m venv $Venv } }
    $ErrorActionPreference = "Continue"
    & $VPy -c "import numpy, pandas, cv2, scipy, tifffile, matplotlib, sklearn, docx, pdfplumber, PIL" *> $null; $have = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($have -ne 0) {
        Step "  installing Python packages (needs internet, a few minutes)" { & $VPy -m pip install --upgrade pip }
        Step "  installing Python packages" { & $VPy -m pip install -r (Join-Path $Root "pipeline\requirements.txt") }
    } else { Write-Host "  Python packages already installed." }
    if (-not $SkipLstm) {
        $ErrorActionPreference = "Continue"
        & $VPy -c "import torch" *> $null; $haveTorch = $LASTEXITCODE
        $gpu = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
        if ($haveTorch -ne 0) {
            if ($gpu) {
                Write-Host "  installing PyTorch (CUDA 12.6 build for the NVIDIA GPU)..." -ForegroundColor Yellow
                & $VPy -m pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126
                if ($LASTEXITCODE -ne 0) { & $VPy -m pip install torch --index-url https://download.pytorch.org/whl/cu126 }
            }
            if (-not $gpu -or $LASTEXITCODE -ne 0) {
                Write-Host "  installing PyTorch (CPU build)..." -ForegroundColor Yellow
                & $VPy -m pip install torch --index-url https://download.pytorch.org/whl/cpu
            }
            & $VPy -c "import torch" *> $null; $haveTorch = $LASTEXITCODE
        }
        $ErrorActionPreference = "Stop"
        if ($haveTorch -ne 0) { Write-Host "  PyTorch could not be installed: the LSTM runs will be skipped." -ForegroundColor Yellow; $SkipLstm = $true }
        else { & $VPy -c "import torch; print('  torch', torch.__version__, '| CUDA available:', torch.cuda.is_available())" }
    }

    # ---- 3. the pipeline from the raw images (resumes)
    $runArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Root "pipeline\canopy_run_all.ps1"),
                 "-OutDir", $OutDir, "-DataDir", $DataDir, "-Workers", $Workers, "-Python", $VPy, "-ScriptDir", (Join-Path $Root "pipeline"))
    Step "[3/6] Pipeline from the raw images (the long step: reads every image; resumes if interrupted)..." { & powershell @runArgs }

    # ---- 4. every analysis for all 36 indices (+ LSTM)
    $allArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Root "pipeline\canopy_all_indices.ps1"),
                 "-OutDir", $OutDir, "-Python", $VPy, "-Seeds", $Seeds)
    if ($SkipLstm) { $allArgs += "-SkipLstm" }
    Step "[4/6] Analyses for all 36 indices$(if ($SkipLstm) { ' (LSTM skipped)' } else { ' incl. LSTM' })..." { & powershell @allArgs }

    # ---- 5. dashboard data
    Step "[5/6] Dashboard data (public\data)..." {
        & $VPy (Join-Path $Root "tools\prepare_data.py") --analysis $OutDir `
            --prev-lstm (Join-Path $OutDir "lstm_daily") `
            --dense-lstm (Join-Path $OutDir "lstm_dense") `
            --dense-note "Sun-angle-adjusted values + within-day spread, all 36 indices" `
            --ablation (Join-Path $OutDir "lstm_nospread") `
            --eval-dirs (Join-Path $OutDir "eval_lstm") `
            --docs (Join-Path $Root "reference-docs") `
            --frames-from $DataDir
    }

    # ---- 5b. BIFoR site data (optional)
    if ($BiforDir -ne "") {
        if (-not (Test-Path -LiteralPath $BiforDir)) { throw "BIFoR folder not found: $BiforDir" }
        $bArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Root "pipeline\canopy_bifor.ps1"),
                   "-OutDir", $OutDir, "-BiforDir", $BiforDir, "-NoBuild")
        if ($SkipLstm) { $bArgs += "-SkipDeep" }
        if ($Ablate -and -not $SkipLstm) { $bArgs += "-Ablate" }
        Step "[5b/6] BIFoR site data and multimodal models..." { & powershell @bArgs }
    }

    # ---- 6. Node.js, npm install, build
    Write-Host "`n[6/6] Building the dashboard..." -ForegroundColor Cyan
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Write-Host "  Node.js not found - installing the LTS with winget..." -ForegroundColor Yellow
        winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
        Refresh-Path
        if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "npm not found after installing Node.js. Close PowerShell, open it again in this folder and re-run the same command." }
    }
    & node -v
    Step "  npm install" { & npm install --no-audit --no-fund }
    Step "  npm run build" { & npm run build }

    Write-Host "`nFinished." -ForegroundColor Green
    Write-Host "  Analysis results : $OutDir"
    Write-Host "  Dashboard build  : $(Join-Path $Root 'dist')"
    Write-Host "  Look at it       : npm run preview   -> http://localhost:4173/"
    Write-Host "  Log              : $Log"
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    Write-Host "Fix the problem above and run the SAME command again - it resumes where it stopped."
    Write-Host "Log: $Log"
    if ($transcribing) { try { Stop-Transcript | Out-Null } catch {} }
    exit 1
}
if ($transcribing) { try { Stop-Transcript | Out-Null } catch {} }
