# Build a one-file GUI binary on Windows (run in PowerShell).
# Run from the scripts directory or repo root.

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SrcDir = Join-Path $ScriptDir "..\TUNGTE_Aware\WEW-installer-src"

Set-Location $SrcDir

python -m pip install -e ".[build]"

# The spec drops the bundled libfontconfig so the host's fontconfig parses
# the host's fonts config (avoids warnings on newer Fedora/Bazzite releases).
# Keep the build flags in the spec, not here.
pyinstaller --noconfirm cpyte-installer.spec

Write-Host "Built: $SrcDir\dist\cpyte-installer.exe"
