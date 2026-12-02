# Optional: better vocal notes with YourMT3+ (Apache-2.0). Safe to re-run.
#   powershell -ExecutionPolicy Bypass -File scripts\setup-yourmt3.ps1
# Needs git-lfs and an NVIDIA GPU. Without it, the app uses its built-in pitch tracker.
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$Dir = Join-Path $Root '.tools\yourmt3'
$Commit = '5e66c1ea173a8186e0d20432b841d3180cc015b5'
$Run = 'amt/logs/2024/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/checkpoints/last.ckpt'
$Sha = 'ae38e415c79efd5592dcb9b658cdb99ddb11d4c4e1eaa364cab04a052473fc25'

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed" } }

& git lfs version | Out-Null; Check 'git-lfs'
if (-not (Test-Path (Join-Path $Dir '.git'))) {
    $env:GIT_LFS_SKIP_SMUDGE = '1'   # only the one model below, not every model
    & git clone https://huggingface.co/spaces/mimbres/YourMT3 $Dir; Check 'git clone'
    & git -C $Dir checkout --quiet $Commit; Check 'git checkout'
    $env:GIT_LFS_SKIP_SMUDGE = $null
}
$ckpt = Join-Path $Dir $Run
if (-not (Test-Path $ckpt) -or (Get-FileHash $ckpt).Hash -ne $Sha) {
    & git -C $Dir lfs pull --include $Run; Check 'model download'
    if ((Get-FileHash $ckpt).Hash -ne $Sha) { throw 'the downloaded model does not match' }
}
$py = Join-Path $Dir '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { & py -3.11 -m venv (Join-Path $Dir '.venv'); Check 'venv' }
& $py -m pip install -r (Join-Path $Root 'backend\requirements-yourmt3.lock') --extra-index-url https://download.pytorch.org/whl/cu128
Check 'pip install'
Write-Host "`nDone. New songs will use YourMT3+ for vocals." -ForegroundColor Green
