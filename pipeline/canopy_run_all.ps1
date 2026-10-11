# canopy_run_all.ps1
# One-command runner for the whole BIFoR canopy pipeline (QC -> camera shift -> ROIs -> spectra).
#
#   Stage A (automatic):   inventory, 8-bit check, daily summary, quicklooks, cube check, camera shift
#   Stage B (ROIs):        AUTOMATIC by default (tile grid over clean canopy, towers/poles/shadow excluded) - no clicking,
#                          no prompts, safe to leave unattended. -ManualROI switches to the interactive drawing window.
#   Stage C (automatic):   ROI overlays, spectra for every month and both cameras, merged spectra file
#   Stage D (automatic):   tile QC (drops sky/clipped tiles) + the 35 BIFOR vegetation indices (relative to a reference window)
#                          + phenology (shared curve vs tile-specific differences, maps). Figures need: pip install matplotlib
#
# Run from PowerShell on a desktop session (the ROI window needs a screen):
#   powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_run_all.ps1"
# FROM ZERO on a new PC (two commands):
#   1) powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_setup.ps1"          (once: Python env + packages + checks)
#   2) powershell -ExecutionPolicy Bypass -File "D:\# Mohid-FYP\canopy\canopy_run_all.ps1" -Fresh  (everything, automatic, unattended)
#   If it stops, run the same command WITHOUT -Fresh: it resumes where it left off.
# Useful switches:
#   -Fresh            move any earlier results into a _previous_<time> folder and redo ALL steps from the raw images
#   -ForceAutoROI     regenerate the automatic ROIs even if labels_<camera>.npy already exist (also deletes old spectra)
#   -ManualROI        draw ROIs by hand in a window instead (needs you at the PC)
#   -OutDir <folder>  project folder (default D:\# Mohid-FYP\canopy)
#   -DataDir <folder> folder containing "Dataset 245" and "Dataset 246" (found automatically if possible)
#   -SkipQC           skip Stage A (when the inventory etc. are already up to date)
#   -SkipSpectra      stop after the ROI overlays
#   -Register         also align the 25 bands inside every frame (much slower)
#   -VerifyN 500      number of raw/cube pairs to check (default 200)
#   -IndicesOnly      only (re)run tile-qc + the 35 vegetation indices from the existing spectra_all.csv
#   -SkipIndices      do everything except the indices stage
#   -BandMap <file>   use your own band_map.json (default: <OutDir>\band_map.json, created from the BIFOR B00..B24 list)

param(
    [string]$OutDir = "D:\# Mohid-FYP\canopy",
    [string]$DataDir = "D:\# Mohid-FYP\Dataset",
    [switch]$Fresh,
    [switch]$ForceAutoROI,
    [switch]$ManualROI,
    [switch]$SkipQC,
    [switch]$SkipSpectra,
    [switch]$Register,
    [switch]$IndicesOnly,
    [switch]$SkipIndices,
    [string]$BandMap = "",
    [string]$RefStart = "2026-03-15",
    [string]$RefEnd = "2026-04-15",
    [int]$VerifyN = 200,
    [int]$Workers = 4,
    [string]$RefDate = "2026-04-15",
    [string]$Python = "",      # optional: python.exe to use (default: <OutDir>\.venv, else python on PATH)
    [string]$ScriptDir = ""    # optional: folder holding canopy_pipeline.py (default: OutDir)
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ScriptDir)) { $ScriptDir = $OutDir }
$Script    = Join-Path $ScriptDir "canopy_pipeline.py"

# DataDir = the folder that contains "Dataset 245" and "Dataset 246" (default: D:\# Mohid-FYP\Dataset).
# If that default does not exist, look for the folders automatically near the project folder.
if (-not (Test-Path -LiteralPath (Join-Path $DataDir "Dataset 245\2026"))) {
    $found = ""
    $proj = Split-Path $OutDir -Parent
    foreach ($c in @($proj, (Join-Path $proj "Dataset"))) {
        if (Test-Path -LiteralPath (Join-Path $c "Dataset 245\2026")) { $found = $c; break }
    }
    if ($found -eq "") {
        $hit = Get-ChildItem -LiteralPath $proj -Directory -Recurse -Depth 3 -ErrorAction SilentlyContinue | Where-Object { $_.Name -eq "Dataset 245" } | Select-Object -First 1
        if ($hit) { $found = Split-Path $hit.FullName -Parent }
    }
    $DataDir = $found
}
if ([string]::IsNullOrWhiteSpace($DataDir)) { $Root245 = ""; $Root246 = "" }
else { $Root245 = Join-Path $DataDir "Dataset 245\2026"; $Root246 = Join-Path $DataDir "Dataset 246\2026" }
$Cameras   = @("245", "246")
$Months    = @("2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06")

$Inventory = Join-Path $OutDir "inventory_v2.csv"
$Frames    = Join-Path $OutDir "analysis_frames.csv"
$ShiftCsv  = Join-Path $OutDir "camera_shift.csv"
$SpectraAll = Join-Path $OutDir "spectra_all.csv"
$TileQc    = Join-Path $OutDir "tile_qc.csv"
$SpectraDaily = Join-Path $OutDir "spectra_daily.csv"
$IndicesCsv = Join-Path $OutDir "indices_daily.csv"
$Log       = Join-Path $OutDir ("canopy_run_all_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Start-Transcript -Path $Log

# Prefer the project's virtual environment, otherwise whatever 'python' is on PATH.
$VenvPython = Join-Path $OutDir ".venv\Scripts\python.exe"
if (-not [string]::IsNullOrWhiteSpace($Python)) { } elseif (Test-Path $VenvPython) { $Python = $VenvPython } else { $Python = "python" }

function Invoke-Step {
    param([string]$Title, [string[]]$CmdArgs)
    Write-Host ("`n" + $Title) -ForegroundColor Cyan
    & $Python $Script @CmdArgs
    if ($LASTEXITCODE -ne 0) { throw ($Title + " failed with exit code " + $LASTEXITCODE) }
}

function Invoke-IndexStage {
    if ([string]::IsNullOrWhiteSpace($BandMap)) { $script:BandMap = Join-Path $OutDir "band_map.json" }
    if (-not (Test-Path $BandMap)) {
        Invoke-Step "[D0] Band map from the BIFOR B00..B24 list..." @("make-band-map", "--out", $BandMap)
    }
    if (-not (Test-Path $SpectraAll)) { throw "Missing $SpectraAll - run the spectra stage first." }
    Invoke-Step "[D1] Tile QC (drop sky/clipped tiles) + daily table..." @("tile-qc", $SpectraAll, "--qc-out", $TileQc, "--daily-out", $SpectraDaily)
    Invoke-Step "[D2] 35 vegetation indices (relative to the reference window)..." @("indices", $SpectraDaily, $BandMap, "--relative-ref", $RefStart, $RefEnd, "--out", $IndicesCsv)
    Invoke-Step "[D3] Phenology: shared camera curve vs tile-specific differences + maps..." @("phenology", $IndicesCsv, "--out", (Join-Path $OutDir "tile_phenology.csv"), "--figdir", (Join-Path $OutDir "phenology_figures"))
}

try {
    if (-not (Test-Path $Script))  { throw "Python script not found: $Script" }
    if (-not $IndicesOnly) {
        if ([string]::IsNullOrWhiteSpace($DataDir)) { throw "Could not find the Dataset 245 / Dataset 246 folders. Re-run with -DataDir '<folder that contains them>'." }
        if (-not (Test-Path $Root245)) { throw "Dataset 245 folder not found: $Root245" }
        if (-not (Test-Path $Root246)) { throw "Dataset 246 folder not found: $Root246" }
    }

    & $Python --version
    if ($LASTEXITCODE -ne 0) { throw "Python was not found. Edit `$Python in this file." }

    # Guard: make sure canopy_pipeline.py in the project folder is the NEW version.
    $ErrorActionPreference = "Continue"
    & $Python $Script track-shift --help *> $null
    $guardExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($guardExit -ne 0) { throw "canopy_pipeline.py is the old version (no track-shift command). Replace it with the new file and re-run." }

    if ($IndicesOnly) { $SkipQC = $true; $SkipSpectra = $true }
    if ($Fresh -and ($SkipQC -or $IndicesOnly)) { throw "-Fresh cannot be combined with -SkipQC or -IndicesOnly." }

    # Preflight: the Python packages the pipeline needs
    $ErrorActionPreference = "Continue"
    & $Python -c "import numpy, pandas, cv2, scipy, tifffile" *> $null
    $pkgExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($pkgExit -ne 0) { throw "Python packages are missing. Run canopy_setup.ps1 first (it creates .venv and installs them)." }

    # -Fresh: keep old results in a backup folder instead of deleting them
    if ($Fresh) {
        $old = Join-Path $OutDir ("_previous_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
        New-Item -ItemType Directory -Force -Path $old | Out-Null
        foreach ($pt in @("inventory*.csv*", "analysis_frames.csv", "camera_shift.csv", "daily_summary.csv", "check_8bit.csv", "verify_cubes.csv", "labels_*", "roi_*.csv", "spectra_*.csv", "tile_qc.csv", "tile_phenology*.csv", "indices_daily.csv", "band_map.json")) {
            Get-ChildItem -LiteralPath $OutDir -Filter $pt -File -ErrorAction SilentlyContinue | Move-Item -Destination $old
        }
        foreach ($dn in @("quicklooks", "phenology_figures", "roi_overlays_245", "roi_overlays_246")) {
            $dp = Join-Path $OutDir $dn
            if (Test-Path -LiteralPath $dp) { Move-Item -LiteralPath $dp -Destination $old }
        }
        Write-Host ("[Fresh] Earlier results moved to " + $old) -ForegroundColor Yellow
    }

    # After moving to another PC the stored image paths are stale: re-point them (safe to repeat).
    if (-not $IndicesOnly) {
        $rb = @("rebase-paths") + @($Inventory, $Frames, $ShiftCsv | Where-Object { Test-Path $_ }) + @("--data-dir", $DataDir)
        if ($rb.Count -gt 3) { Invoke-Step "[0] Re-pointing stored image paths to $DataDir ..." $rb }
    }

    # ------------------------------------------------------------------ Stage A
    if (-not $SkipQC) {
        Invoke-Step "[A1] Inventory and QC (resume enabled)..." @("inventory", $Root245, $Root246, "--workers", $Workers, "--resume", "--out", $Inventory)
        Invoke-Step "[A2] Check 8-bit images are mosaics..."   @("check-8bit", $Inventory, "--out", (Join-Path $OutDir "check_8bit.csv"))
        Invoke-Step "[A3] Daily summary and analysis frames (10:00-14:00 UTC)..." @("daily-summary", $Inventory, "--out", (Join-Path $OutDir "daily_summary.csv"), "--frames-out", $Frames, "--hours", "10", "14")
        Invoke-Step "[A4] Quicklook images (all months)..."    @("quicklook", $Inventory, "--outdir", (Join-Path $OutDir "quicklooks"))
        Invoke-Step "[A5] Verify raw/cube pairs..."            @("verify-cubes", $Root245, $Root246, "--n", $VerifyN, "--out", (Join-Path $OutDir "verify_cubes.csv"))
        Invoke-Step "[A6] Camera shift per day (reference $RefDate)..." @("track-shift", $Inventory, "--ref-date", $RefDate, "--workers", $Workers, "--out", $ShiftCsv)
    }
    else {
        Write-Host "`n[A] Skipped (-SkipQC). Using existing files in $OutDir" -ForegroundColor Yellow
    }
    foreach ($f in @($Inventory, $Frames, $ShiftCsv)) {
        if (-not (Test-Path $f)) { throw "Missing $f - run without -SkipQC first." }
    }

    # ------------------------------------------------------------------ Stage B
    foreach ($cam in $Cameras) {
        $labels = Join-Path $OutDir ("labels_" + $cam + ".npy")
        $needROI = $true
        if ((Test-Path $labels) -and (-not $ForceAutoROI)) {
            # a labels file with no ROI in it counts as "missing"
            $ErrorActionPreference = "Continue"
            & $Python $Script label-info $labels
            $liExit = $LASTEXITCODE
            $ErrorActionPreference = "Stop"
            if ($liExit -eq 0) {
                $needROI = $false
                Write-Host ("[B] Camera " + $cam + ": ROI labels already exist - keeping them (use -ForceAutoROI to regenerate).") -ForegroundColor Yellow
            }
            else {
                Write-Host ("[B] Camera " + $cam + ": the labels file has NO ROI - creating ROIs.") -ForegroundColor Yellow
            }
        }
        if ($needROI) {
            if ($ManualROI) {
                Write-Host ("`n[B] Draw ROIs for camera " + $cam) -ForegroundColor Cyan
                Write-Host "    A window opens. 1) click at least 3 corners around a crown"
                Write-Host "                    2) press Enter (with the picture window selected) to CLOSE the ROI -> 'ROI n closed' appears here"
                Write-Host "                    3) repeat for more ROIs, then press q or Esc to save and quit."
                Write-Host "    u = undo point, d = delete last ROI, s = save. Avoid towers, sky and deep shadow."
                Read-Host "    Press Enter to open the window"
                Invoke-Step ("[B] draw-rois camera " + $cam) @("draw-rois", "--inventory", $Inventory, "--camera", $cam, "--ref-date", $RefDate, "--out", $labels)
            }
            else {
                Invoke-Step ("[B] Automatic ROIs, camera " + $cam + " (no clicking)...") @("auto-rois", $Inventory, "--camera", $cam, "--ref-date", $RefDate, "--out", $labels)
            }
            Invoke-Step ("[B] check labels camera " + $cam) @("label-info", $labels)
            # spectra made with the OLD ROIs are out of date now
            Remove-Item (Join-Path $OutDir ("spectra_" + $cam + "_*.csv")) -ErrorAction SilentlyContinue
        }
    }

    # ------------------------------------------------------------------ Stage C
    foreach ($cam in $Cameras) {
        $labels = Join-Path $OutDir ("labels_" + $cam + ".npy")
        Invoke-Step ("[C1] ROI overlay check, camera " + $cam + "...") @("overlay-rois", $Inventory, $labels, "--camera", $cam, "--shift-table", $ShiftCsv, "--outdir", (Join-Path $OutDir ("roi_overlays_" + $cam)))
    }
    Write-Host "`nWhen you are back: open labels_245_overlay.png / labels_246_overlay.png (in the output folder) (the ROI tiles) and the roi_overlays_245 / _246 folders (tiles over the season)." -ForegroundColor Yellow

    if ($SkipSpectra) {
        Write-Host "`n[C2] Spectra skipped (-SkipSpectra)." -ForegroundColor Yellow
    }
    else {
        foreach ($cam in $Cameras) {
            $labels = Join-Path $OutDir ("labels_" + $cam + ".npy")
            $roiCsv = Join-Path $OutDir ("roi_" + $cam + ".csv")
            foreach ($m in $Months) {
                $out = Join-Path $OutDir ("spectra_" + $cam + "_" + $m + ".csv")
                $cmd = @("roi-spectra", $Frames, $labels, "--camera", $cam, "--month", $m, "--workers", $Workers, "--resume", "--shift-table", $ShiftCsv, "--out", $out)
                if (Test-Path $roiCsv) { $cmd += @("--roi-table", $roiCsv) }
                if ($Register)         { $cmd += "--register" }
                Invoke-Step ("[C2] Spectra camera " + $cam + " month " + $m + "...") $cmd
            }
        }
        Invoke-Step "[C3] Merge all spectra..." @("merge-csv", (Join-Path $OutDir "spectra_2*_2026-*.csv"), "--out", $SpectraAll)
    }

    # ------------------------------------------------------------------ Indices
    if ($SkipIndices -or ($SkipSpectra -and (-not $IndicesOnly))) {
        Write-Host "`nIndices skipped. Run later with: -IndicesOnly" -ForegroundColor Yellow
    }
    else {
        Invoke-IndexStage
    }

    Write-Host "`nFinished." -ForegroundColor Green
    Write-Host "Outputs are in: $OutDir"
    Write-Host "Log file: $Log"
}
catch {
    Write-Host ("`nSTOPPED: " + $_) -ForegroundColor Red
    Write-Host ("Check the log. The run log is: " + $Log)
    exit 1
}
finally {
    Stop-Transcript | Out-Null
}
