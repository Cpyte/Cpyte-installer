#!/usr/bin/env bash
set -euo pipefail

# Build a one-file GUI binary for the current OS.
# Run from repo root or from this scripts/ directory.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="${SCRIPT_DIR}/../TUNGTE_Aware/WEW-installer-src"

cd "${SRC_DIR}"

python -m pip install -e ".[build]"

pyinstaller \
  --noconfirm \
  --onefile \
  --windowed \
  --name cpyte-installer \
  --collect-all installer \
  installer/app.py

echo "Built: ${SRC_DIR}/dist/cpyte-installer"
