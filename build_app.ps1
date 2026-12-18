$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "Building SRASTI.exe..." -ForegroundColor Cyan
& ".\.venv\Scripts\pyinstaller.exe" --noconfirm --clean "SRASTI.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}
Write-Host "Build complete: $PSScriptRoot\dist\SRASTI\SRASTI.exe" -ForegroundColor Green
