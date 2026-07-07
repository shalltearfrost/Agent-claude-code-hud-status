# Creates an "AI Overlay" shortcut on the Desktop (and, with -Startup, in autostart).
# Finds the exe (if built) or pythonw to run from source on its own.
#   powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
#   powershell -ExecutionPolicy Bypass -File create_shortcut.ps1 -Startup
param([switch]$Startup)

$ErrorActionPreference = "Stop"
$proj = Split-Path -Parent $MyInvocation.MyCommand.Path
$icon = Join-Path $proj "ai_overlay.ico"
$exe  = Join-Path $proj "dist\AI Overlay.exe"

if (Test-Path $exe) {
    $target = $exe
    $arguments = ""
    Write-Host "Using the built exe."
} else {
    $pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if (-not $pyw) {
        $py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
        if ($py) { $pyw = Join-Path (Split-Path $py) "pythonw.exe" }
    }
    if (-not $pyw -or -not (Test-Path $pyw)) {
        Write-Error "pythonw.exe not found. Install Python or build the exe first (build.ps1)."
        exit 1
    }
    $target = $pyw
    $arguments = '"' + (Join-Path $proj "ai_overlay.py") + '"'
    Write-Host "Using pythonw: $pyw"
}

# Save the .lnk to a temporary (ASCII) folder, then copy it — this works around
# the COM Save failure on Cyrillic OneDrive paths (Desktop).
$tmp = Join-Path $env:TEMP "AI Overlay.lnk"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($tmp)
$lnk.TargetPath = $target
$lnk.Arguments = $arguments
$lnk.WorkingDirectory = $proj
$lnk.WindowStyle = 7
$lnk.Description = "Translucent AI status overlay for VS Code"
if (Test-Path $icon) { $lnk.IconLocation = $icon }
$lnk.Save()

$dests = @([Environment]::GetFolderPath('Desktop'))
if ($Startup) { $dests += [Environment]::GetFolderPath('Startup') }
foreach ($d in $dests) {
    $dst = Join-Path $d "AI Overlay.lnk"
    Copy-Item -LiteralPath $tmp -Destination $dst -Force
    Write-Host ("Shortcut created: " + $dst) -ForegroundColor Green
}
Remove-Item $tmp -ErrorAction SilentlyContinue
