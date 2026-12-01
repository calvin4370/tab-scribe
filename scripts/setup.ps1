# Tab Scribe one-time setup (safe to re-run).
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-Cpu] [-SkipSmoke] [-Dev]
#   -Dev also installs FluidSynth + the GeneralUser GS soundfont for the accuracy tests
# Installs: local ffmpeg (.tools\ffmpeg), Python venv with CUDA PyTorch and the ML stack
# (backend\.venv, from backend\requirements.lock), model weights (models\), and the
# Electron app (app\node_modules + build). Roughly 8-10 GB of downloads on first run.
param(
    [switch]$Cpu,
    [switch]$SkipSmoke,
    [switch]$Dev
)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $Root

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Yellow }
function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd not found. $hint" }
}

Step 'Checking prerequisites'
Need 'py' 'Install Python 3.11 from python.org (with the py launcher).'
& py -3.11 --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required (py -3.11).' }
Need 'node' 'Install Node.js 20+ from nodejs.org.'
Need 'git' 'Install Git from git-scm.com.'
$hasGpu = $false
if (-not $Cpu -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
    $gpu = (& nvidia-smi --query-gpu=name --format=csv,noheader) -join ', '
    if ($LASTEXITCODE -eq 0 -and $gpu) { $hasGpu = $true; Write-Host "GPU: $gpu" }
}
if (-not $hasGpu) { Write-Host 'No NVIDIA GPU in use: everything will run on the CPU (much slower).' }

Step 'ffmpeg'
$ffmpeg = Join-Path $Root '.tools\ffmpeg\bin\ffmpeg.exe'
if (Test-Path $ffmpeg) {
    Write-Host 'already installed'
} else {
    New-Item -ItemType Directory -Force (Join-Path $Root '.tools') | Out-Null
    $zip = Join-Path $env:TEMP 'tabscribe-ffmpeg.zip'
    Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip
    $tmp = Join-Path $env:TEMP 'tabscribe-ffmpeg'
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    Expand-Archive $zip -DestinationPath $tmp
    $dir = Get-ChildItem $tmp -Directory | Select-Object -First 1
    Move-Item $dir.FullName (Join-Path $Root '.tools\ffmpeg')
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

if ($Dev) {
    Step 'Test tools (FluidSynth, GeneralUser GS soundfont)'
    $fs = Join-Path $Root '.tools\fluidsynth\bin\fluidsynth.exe'
    if (-not (Test-Path $fs)) {
        $zip = Join-Path $env:TEMP 'tabscribe-fluidsynth.zip'
        Invoke-WebRequest 'https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.3/fluidsynth-v2.6.3-win10-x64-cpp11.zip' -OutFile $zip
        $tmp = Join-Path $env:TEMP 'tabscribe-fluidsynth'
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        Expand-Archive $zip -DestinationPath $tmp
        $dir = Get-ChildItem $tmp -Directory | Select-Object -First 1
        Move-Item $dir.FullName (Join-Path $Root '.tools\fluidsynth')
        Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
    $sf = Join-Path $Root '.tools\soundfonts\GeneralUser-GS.sf2'
    if (-not (Test-Path $sf)) {
        New-Item -ItemType Directory -Force (Split-Path $sf) | Out-Null
        Invoke-WebRequest 'https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2' -OutFile $sf
    }
}

Step 'Python environment'
$venvPy = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { & py -3.11 -m venv (Join-Path $Root 'backend\.venv') }
& $venvPy -m pip install --upgrade pip --quiet
$torchIndex = if ($hasGpu) { 'https://download.pytorch.org/whl/cu128' } else { 'https://download.pytorch.org/whl/cpu' }
$lock = Join-Path $Root 'backend\requirements.lock'
if ($hasGpu) {
    # Pinned, conflict-free set (installed without the resolver: basic-pitch would
    # otherwise pull TensorFlow, and some packages would replace CUDA torch with CPU torch).
    & $venvPy -m pip install --no-deps -r $lock --extra-index-url $torchIndex
} else {
    $cpuLock = Join-Path $env:TEMP 'tabscribe-cpu.lock'
    (Get-Content $lock) -replace '\+cu\d+', '' | Set-Content $cpuLock
    & $venvPy -m pip install --no-deps -r $cpuLock --extra-index-url $torchIndex
}
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
& $venvPy -m pip install --no-deps -e (Join-Path $Root 'backend')
& $venvPy -m pip install --quiet 'setuptools<82'

Step 'Model weights'
& $venvPy -m tabscribe.models_dl --all
if ($LASTEXITCODE -ne 0) { throw 'model download failed' }

Step 'Desktop app'
Push-Location (Join-Path $Root 'app')
& npm ci
if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
& npm run build
if ($LASTEXITCODE -ne 0) { throw 'app build failed' }
Pop-Location

Step 'Checking everything'
if ($SkipSmoke) { & $venvPy -m tabscribe.doctor } else { & $venvPy -m tabscribe.doctor --smoke }
if ($LASTEXITCODE -ne 0) { throw 'doctor reported problems (see above)' }

Write-Host "`nDone. Start Tab Scribe with:  scripts\start.ps1" -ForegroundColor Green
