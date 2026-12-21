# watch_render3.ps1 — GitHub Actions render watcher (rdj-malibu-dome)
# Usage: .\scripts\watch_render3.ps1 <run-id> [<project-slug>]
#   - Auto-loads GH_TOKEN from C:\Users\iskan\.config\opencode\.env,
#     falling back to extracting the ghp_ token from `git remote -v`.
#   - Blocks on a single `gh run watch <run-id> --exit-status`.
#   - Downloads artifacts into out/<project-slug>/ (overwriting stale root files).
#   - Prints clickable file:///D:/vidrush%20documentary/out/<project-slug>/... links.
#   - Deletes remote Actions artifacts after download.

param(
    [Parameter(Mandatory=$true)]
    [string]$RunId,

    [string]$ProjectSlug = "rdj-malibu-dome"
)

$ErrorActionPreference = "Stop"
$RepoRoot = "D:\vidrush documentary"
$OutRoot  = Join-Path $RepoRoot "out"
$ProjectDir = Join-Path $OutRoot $ProjectSlug
$EnvFile  = "C:\Users\iskan\.config\opencode\.env"
$Repo     = "jvis9999-droid/vd1"

Write-Host "== watch_render3.ps1: run $RunId -> out/$ProjectSlug ==" -ForegroundColor Cyan

# --- 1. Load GH_TOKEN from .env (or extract from git remote -v) ---
$ghToken = $null
if (Test-Path $EnvFile) {
    $line = Select-String -Path $EnvFile -Pattern "^GH_TOKEN=" | Select-Object -First 1
    if ($line) {
        $ghToken = $line.Line.Split('=', 2)[1]
        Write-Host "GH_TOKEN loaded from .env ($($ghToken.Length) chars)"
    }
}
if (-not $ghToken) {
    $match = git remote -v | Select-String -Pattern "ghp_[^@\s]+" | Select-Object -First 1
    if ($match) {
        $ghToken = $match.Matches[0].Value
        Write-Host "GH_TOKEN extracted from git remote -v ($($ghToken.Length) chars)"
    }
}
if (-not $ghToken) {
    Write-Error "No GH_TOKEN found in $EnvFile or git remote -v. Aborting."
}
$env:GH_TOKEN = $ghToken

# --- 2. Ensure the project output directory exists ---
New-Item -ItemType Directory -Path $ProjectDir -Force | Out-Null

# --- 3. Watch the run (single blocking call, no polling loop) ---
Write-Host "Watching run $RunId ..." -ForegroundColor Yellow
gh run watch $RunId --exit-status
if ($LASTEXITCODE -ne 0) {
    Write-Error "gh run watch $RunId failed (exit $LASTEXITCODE)."
}

# --- 4. Download all artifacts into out/<project-slug>/ ---
Write-Host "Downloading artifacts into $ProjectDir ..." -ForegroundColor Yellow
gh run download $RunId -D $ProjectDir --clobber
if ($LASTEXITCODE -ne 0) {
    Write-Error "gh run download $RunId failed (exit $LASTEXITCODE)."
}

# --- 5. Move any stale root-level artifact files into out/<project-slug>/ ---
$rootFiles = @("DRAFT_360p.mp4", "FINAL_1080p.mp4", "qa_grid.jpg", "THUMBNAIL.png", "ATTRIBUTION.txt")
foreach ($f in $rootFiles) {
    $src = Join-Path $OutRoot $f
    if (Test-Path $src) {
        Move-Item -Path $src -Destination (Join-Path $ProjectDir $f) -Force
        Write-Host "Moved stale root file: $f -> out/$ProjectSlug/$f"
    }
}

# --- 6. Print clickable file:/// links ---
$links = @(
    "DRAFT_360p.mp4",
    "FINAL_1080p.mp4",
    "qa_grid.jpg",
    "THUMBNAIL.png",
    "ATTRIBUTION.txt"
)
Write-Host "`n== Clickable links (out/$ProjectSlug) ==" -ForegroundColor Cyan
foreach ($f in $links) {
    $p = Join-Path $ProjectDir $f
    if (Test-Path $p) {
        $url = "file:///D:/vidrush%20documentary/out/$ProjectSlug/$f"
        Write-Host "[$f]($url)"
    }
}

# --- 7. Delete remote Actions artifacts (storage ~0 MB) ---
Write-Host "`nListing remote artifacts for run $RunId ..." -ForegroundColor Yellow
$artifactIds = gh api /repos/$Repo/actions/runs/$RunId/artifacts --jq '.artifacts[].id' 2>$null
if ($LASTEXITCODE -eq 0 -and $artifactIds) {
    foreach ($id in $artifactIds) {
        Write-Host "Deleting artifact $id ..."
        gh api -X DELETE /repos/$Repo/actions/artifacts/$id 2>$null
    }
    Write-Host "Remote artifacts deleted." -ForegroundColor Green
} else {
    Write-Host "No remote artifacts to delete (or API unavailable)."
}

Write-Host "`n== Done: run $RunId artifacts in out/$ProjectSlug ==" -ForegroundColor Green
