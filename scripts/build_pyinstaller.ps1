# Build a one-file GUI binary on Windows (run in PowerShell).
# Run from the scripts directory or repo root.

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SrcDir = Join-Path $ScriptDir "..\TUNGTE_Aware\WEW-installer-src"

Set-Location $SrcDir

python -m pip install -e ".[build]"

pyinstaller `
  --noconfirm `
  --onefile `
  --windowed `
  --name cpyte-installer `
  --collect-all installer `
  installer/app.py

Write-Host "Built: $SrcDir\dist\cpyte-installer.exe"
