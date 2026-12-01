# Start Tab Scribe (builds the app first if needed).
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 [-Dev] [-Shortcut]
#   -Dev       hot-reloading development mode
#   -Shortcut  also create a "Tab Scribe" shortcut on the desktop
param([switch]$Dev, [switch]$Shortcut)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$App = Join-Path $Root 'app'

if (-not (Test-Path (Join-Path $Root 'backend\.venv\Scripts\python.exe'))) {
    throw 'Not set up yet: run scripts\setup.ps1 first.'
}

if ($Shortcut) {
    $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Tab Scribe.lnk'
    $sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $sh.TargetPath = 'powershell.exe'
    $sh.Arguments = "-ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`""
    $sh.WorkingDirectory = "$Root"
    $sh.IconLocation = (Join-Path $App 'node_modules\electron\dist\electron.exe') + ',0'
    $sh.Save()
    Write-Host "Shortcut created: $lnk"
}

Push-Location $App
try {
    if ($Dev) {
        & npm run dev
    } else {
        if (-not (Test-Path (Join-Path $App 'out\main\index.js'))) { & npm run build }
        & (Join-Path $App 'node_modules\.bin\electron.cmd') .
    }
} finally {
    Pop-Location
}
