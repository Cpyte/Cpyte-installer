# WEW-installer

Cross-platform (Windows / Linux / macOS) **one-shot GUI installer** for the Cpyte ecosystem (PyQt6, PyInstaller-friendly). It installs from **network registries** (PyPI, CPM registry) and can be used afterward as a **version/cleanup manager** (uninstall related Python packages in the current environment).

## Location

- Source app: `TUNGTE_Aware/WEW-installer-src/`
- Build scripts: `scripts/` (`build_pyinstaller.sh`, `build_pyinstaller.ps1`)

## What it installs (selectable)

- **Required:** `cpyte` (compiler, provides `cpy`)
- **Optional (everything else):** `cpyte-cpm` (provides `cpm`) and CPM packages via `cpm add` (e.g. `@std/math`, `@std/random`, `@std/collections`) into a directory you choose

**Not bundled / not installed by this app:** a **C toolchain** (clang + C standard library/ISO C environment), plus GMP/MPFR/OpenSSL as needed. The **Toolchain** tab shows OS-specific guidance.

## UI

Professional Qt (PyQt6, Fusion style) interface with Install / Packages / Toolchain tabs, background workers for install/uninstall, and persisted preferences.

## Run (development)

```bash
cd TUNGTE_Aware/WEW-installer-src
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -e .
python -m installer.app
```

## Build one-file binary (PyInstaller)

On the target OS, from repo root:

- Linux/macOS: `bash scripts/build_pyinstaller.sh`
- Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File scripts/build_pyinstaller.ps1`

Output is under `TUNGTE_Aware/WEW-installer-src/dist/`.

## CI / GitHub Releases

Workflow: `.github/workflows/build-and-release.yml` (in the `WEW-installer` repo).

- **Tag push** (`v*`, e.g. `git tag v0.1.0 && git push origin v0.1.0`) builds on Linux, macOS, Windows and creates/updates a GitHub Release with attached binaries:
  - `cpyte-installer-linux-x64`
  - `cpyte-installer-macos-arm64`
  - `cpyte-installer-windows-x64.exe`
- **Manual run**: Actions → “Build installer (PyInstaller) and release” → Run workflow, set `tag` (e.g. `v0.1.0`) to upload into that existing/new release.

If your default branch/repo settings require it, ensure the workflow has `contents: write` (the file sets it). Note: this workflow is meant for the **`WEW-installer` Git repository** (not committed into `WEW`).

## Notes

- **Home/User install** uses `pip install --user` when applicable.
- **System-wide install** may require admin/root depending on your Python/pip setup.
- After install, use the **Packages** tab to list/uninstall Cpyte-related packages from the same Python environment the installer runs in.
