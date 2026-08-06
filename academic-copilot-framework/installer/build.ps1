# AcademicCopilot Windows installer build (RC-5)
#
# Steps:
#   1. python -m pip install pyinstaller
#   2. Run this script
#   3. (optional) install Inno Setup and compile AcademicCopilotSetup.iss

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Building AcademicCopilot.exe with PyInstaller..."
Push-Location $Root
python -m PyInstaller installer/AcademicCopilot.spec --noconfirm --clean
Pop-Location

if (Test-Path "$Root\dist\AcademicCopilot.exe") {
    Write-Host "OK: $Root\dist\AcademicCopilot.exe"
    Write-Host "Next: compile installer/AcademicCopilotSetup.iss with Inno Setup"
} else {
    Write-Host "FAIL: exe not produced"
    exit 1
}
