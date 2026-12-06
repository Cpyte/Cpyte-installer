#!/usr/bin/env bash
set -euo pipefail

# Build a one-file GUI binary for the current OS.
# Run from repo root or from this scripts/ directory.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="${SCRIPT_DIR}/../TUNGTE_Aware/WEW-installer-src"

cd "${SRC_DIR}"

python -m pip install -e ".[build]"

# The spec drops the bundled libfontconfig so the host's fontconfig parses
# the host's /etc/fonts (avoids "invalid attribute 'xsi:nil'" spam on newer
# Fedora/Bazzite releases). Keep the build flags in the spec, not here.
pyinstaller --noconfirm cpyte-installer.spec

echo "Built: ${SRC_DIR}/dist/cpyte-installer"
