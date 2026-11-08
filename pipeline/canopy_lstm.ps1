# canopy_lstm.ps1 - runs the LSTM for ALL indices, the forecast comparison and Gaussian process, rebuilds the dashboard, zips to share.
#   powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_lstm.ps1"
# Uses the GPU if PyTorch can really compute on it, otherwise the CPU. Needs: ts_models.py and indices_daily.csv in the project folder.

param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [int]$Seeds = 3
)
$ErrorActionPreference = "Stop"
$Log = Join-Path $OutDir ("canopy_lstm_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
$Zip = Join-Path $OutDir "lstm_share.zip"
$transcribing = $false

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
    foreach ($f in @("ts_models.py", "indices_daily.csv")) {
        if (-not (Test-Path -LiteralPath (Join-Path $OutDir $f))) { throw "Missing in the project folder: $f" }
    }
    $Ts = Join-Path $OutDir "ts_models.py"

    # ---- which device? (a real calculation, not just is_available)
    Write-Host "`n[0] Checking PyTorch..." -ForegroundColor Cyan
    $ErrorActionPreference = "Continue"
    $o1 = & $Py -c "import torch; print('torch', torch.__version__)" 2>&1
    $importExit = $LASTEXITCODE
    $o2 = & $Py -c "import torch; print(torch.cuda.get_device_name(0)); x=torch.randn(800,800,device='cuda'); print('gpu calc ok', float((x@x).sum()))" 2>&1
    $gpuExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($importExit -ne 0) {
        Write-Host ($o1 | Out-String)
        if (($o1 | Out-String) -match "ModuleNotFoundError") { throw "PyTorch is NOT INSTALLED in this environment (.venv). Install it, then run this script again. GPU (GTX 1080 Ti): pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126   or CPU: pip install torch --index-url https://download.pytorch.org/whl/cpu" }
        throw "PyTorch cannot be imported (the DLL error). Install the Visual C++ runtime (winget install -e --id Microsoft.VCRedist.2015+.x64), reopen PowerShell, or switch to the CPU build: pip uninstall torch -y ; pip install torch --index-url https://download.pytorch.org/whl/cpu"
    }
    Write-Host ($o1 | Out-String)
    if ($gpuExit -eq 0) { $Device = "cuda"; Write-Host ($o2 | Out-String); Write-Host "GPU works - using the GPU." -ForegroundColor Green }
    else { $Device = "cpu"; Write-Host ($o2 | Out-String); Write-Host "GPU calculation failed - using the CPU instead (fine for this data)." -ForegroundColor Yellow }

    # ---- the analyses
    # every index column in indices_daily.csv (about 35); a failing index is skipped, not fatal
    $meta = @("camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "brightness")
    $header = (Get-Content -LiteralPath (Join-Path $OutDir "indices_daily.csv") -TotalCount 1).Split(",")
    $all = @($header | Where-Object { $meta -notcontains $_ })
    Write-Host ("`n" + $all.Count + " indices to train: " + ($all -join ", "))
    foreach ($ix in $all) {
        $extra = @()
        if (@("NDRE", "WI_WBI") -notcontains $ix) { $extra = @("--no-plot") }
        try { Step ("[1] LSTM, index " + $ix + ", device " + $Device) { & $Py $Ts lstm --index $ix --device $Device --seeds $Seeds --outdir $OutDir @extra } }
        catch { Write-Host ("  skipped " + $ix + ": " + $_) -ForegroundColor Yellow }
    }
    foreach ($ix in @("NDRE", "WI_WBI")) {
        Step ("[2] Rolling-origin forecast comparison, index " + $ix) { & $Py $Ts eval --index $ix --device $Device --outdir $OutDir }
    }
    Step "[3] Gaussian-process trend and onset, index WI_WBI" { & $Py $Ts gp --index WI_WBI --outdir $OutDir }

    Step "[3b] Combine all LSTM results..." { & $Py (Join-Path $OutDir "canopy_pipeline.py") merge-csv (Join-Path $OutDir "lstm_results_*.csv") --out (Join-Path $OutDir "lstm_all_results.csv") }
    Step "[3c] Rebuild the dashboard (branches + LSTM panel)..." { & $Py (Join-Path $OutDir "build_dashboard.py") $OutDir }

    # ---- zip everything to share
    Write-Host "`n[4] Zipping the results..." -ForegroundColor Cyan
    Stop-Transcript | Out-Null
    $transcribing = $false
    $logName = Split-Path $Log -Leaf
    $files = Get-ChildItem -LiteralPath $OutDir -File | Where-Object {
        ($_.Name -ne "lstm_share.zip") -and ($_.Name -like "lstm_*" -or $_.Name -like "forecast_eval_*" -or $_.Name -like "gp_onset_*" -or $_.Name -like "gp_trend_*" -or $_.Name -eq "canopy_dashboard.html" -or $_.Name -eq $logName)
    }
    Compress-Archive -LiteralPath $files.FullName -DestinationPath $Zip -Force
    Write-Host ("`nFinished. Upload this file to the chat: " + $Zip) -ForegroundColor Green
    Write-Host ("It contains " + $files.Count + " files, including the log with every printed table.")
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    Write-Host ("Copy this red message and the lines above it into the chat. Log: " + $Log)
    if ($transcribing) { try { Stop-Transcript | Out-Null } catch {} }
    exit 1
}
