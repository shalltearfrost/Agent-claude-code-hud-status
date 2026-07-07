# Builds a standalone AI Overlay.exe (the user doesn't need Python installed).
# Run:  powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
$proj = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $proj

Write-Host "==> Installing build dependencies..." -ForegroundColor Cyan
python -m pip install --upgrade pip pyinstaller watchdog pystray Pillow

Write-Host "==> Building exe (PyInstaller)..." -ForegroundColor Cyan
pyinstaller --noconfirm --clean --onefile --noconsole `
    --name "AI Overlay" `
    --icon "ai_overlay.ico" `
    --hidden-import "pystray._win32" `
    --hidden-import "watchdog.observers.read_directory_changes" `
    "ai_overlay.py"

$exe = Join-Path $proj "dist\AI Overlay.exe"
if (Test-Path $exe) {
    Write-Host ("==> Done: " + $exe) -ForegroundColor Green
} else {
    Write-Error "Build failed - exe not found."
    exit 1
}
