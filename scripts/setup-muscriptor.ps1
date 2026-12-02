# Optional: better guitar and bass notes with MuScriptor. Safe to re-run.
#   powershell -ExecutionPolicy Bypass -File scripts\setup-muscriptor.ps1
# First do these yourself:
#   1. Read and accept the model's terms: https://huggingface.co/MuScriptor/muscriptor-large
#      (CC BY-NC 4.0 plus extra terms: non-commercial, and only for music you have rights to)
#   2. Sign in:  uvx hf auth login
# Needs uv, an NVIDIA GPU with 12 GB, and about 11 GB of disk space.
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$Venv = Join-Path $Root '.tools\muscriptor\.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Models = Join-Path $Root 'models\muscriptor'

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed" } }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv not found: see https://docs.astral.sh/uv' }
if (-not (Test-Path $Py)) { & uv venv --python 3.11 $Venv; Check 'venv' }
& uv pip install --python $Py --torch-backend cu128 'muscriptor==0.4.0'; Check 'install'
& $Py -c "import sys; from huggingface_hub import hf_hub_download; [hf_hub_download('MuScriptor/muscriptor-large', f, local_dir=sys.argv[1]) for f in ('config.json', 'model.safetensors')]" $Models
Check 'model download (did you accept the terms and sign in?)'
Write-Host "`nDone. New songs will use MuScriptor for guitar and bass." -ForegroundColor Green
