# Creates Start Menu (and optional Desktop) shortcuts pointing to SRASTI.exe
param(
    [switch]$IncludeDesktop
)

$exePath = Join-Path $PSScriptRoot "dist\SRASTI\SRASTI.exe"
$iconPath = Join-Path $PSScriptRoot "assets\srasti.ico"
if (-not (Test-Path $exePath)) {
    Write-Error "SRASTI.exe not found at $exePath. Run build_app.ps1 first."
    exit 1
}

$wsh = New-Object -ComObject WScript.Shell

$startMenu = [Environment]::GetFolderPath("Programs")
$startShortcut = $wsh.CreateShortcut((Join-Path $startMenu "SRASTI.lnk"))
$startShortcut.TargetPath = $exePath
$startShortcut.WorkingDirectory = Split-Path $exePath
$startShortcut.IconLocation = $iconPath
$startShortcut.Description = "SRASTI Personal AI Desktop Agent"
$startShortcut.Save()
Write-Host "Created Start Menu shortcut: $(Join-Path $startMenu 'SRASTI.lnk')" -ForegroundColor Green

if ($IncludeDesktop) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $deskShortcut = $wsh.CreateShortcut((Join-Path $desktop "SRASTI.lnk"))
    $deskShortcut.TargetPath = $exePath
    $deskShortcut.WorkingDirectory = Split-Path $exePath
    $deskShortcut.IconLocation = $iconPath
    $deskShortcut.Description = "SRASTI Personal AI Desktop Agent"
    $deskShortcut.Save()
    Write-Host "Created Desktop shortcut: $(Join-Path $desktop 'SRASTI.lnk')" -ForegroundColor Green
}
