# WEW-installer

Cross-platform (Windows / Linux / macOS) **one-shot GUI installer** for the Cpyte ecosystem (PyQt6, PyInstaller-friendly). It installs from **network registries** (PyPI, CPM registry) and can also manage/uninstall Cpyte-related Python packages in the current environment.

## Location

- Source app: `TUNGTE_Aware/WEW-installer-src/`
- Build scripts: `scripts/` (`build_pyinstaller.sh`, `build_pyinstaller.ps1`)

## What it installs (selectable)

- **Python 3** (optional auto-install if missing): needed to run `cpy` / `cpm`.
- **Required:** `cpyte` (compiler, provides `cpy`)
- **Optional:** `cpyte-cpm` (provides `cpm`) and CPM packages via `cpm add` (e.g. `@std/math`, `@std/random`, `@std/collections`) into a directory you choose
- **C toolchain** (optional but recommended): clang/LLVM + GMP/MPFR/OpenSSL dev libraries, needed to compile/JIT/AOT Cpyte programs.

## UI

MSI-style setup wizard (PyQt6, Fusion style) with **Back / Next** navigation and an install **progress bar**:

1. **Welcome** — choose Home/User or System scope; optionally install Python.
2. **Components** — select `cpyte`/`cpyte-cpm`/CPM packages and CPM project directory.
3. **Toolchain** — compact detection/status + option to install clang/LLVM and libraries.
4. **Install** — progress/log and a small package manager (refresh/uninstall Cpyte packages).

## Toolchain install behavior

- **Linux (mutable distro):** apt/dnf/pacman (with `pkexec` for a desktop password prompt when needed) for `clang`, `llvm`, and optionally GMP/MPFR/OpenSSL dev packages.
- **Linux (immutable: Bazzite / Silverblue / Kinoite / CoreOS):** `rpm-ostree install` only when explicitly system-scoped (requires a reboot); otherwise a per-user Homebrew install (`brew install llvm gmp mpfr openssl`) or the **official LLVM binary** extracted to `~/.local/share/cpyte-installer/llvm` and linked into `~/.local/bin`.
- **macOS:** Homebrew (`brew install llvm gmp mpfr openssl`), with LLVM tools linked into `~/.local/bin`.
- **Windows:** winget, then choco, then the official LLVM binary in `%LOCALAPPDATA%\cpyte-installer` added to the user PATH; GMP/MPFR/OpenSSL via vcpkg when available.

Home/User scope avoids administrator rights by preferring Homebrew or the per-user LLVM binary. Cpyte discovers GMP/MPFR headers through `brew --prefix`, so the Homebrew packages are enough on immutable distros.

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

Both scripts build `TUNGTE_Aware/WEW-installer-src/cpyte-installer.spec`; output is under `TUNGTE_Aware/WEW-installer-src/dist/`.

The spec deliberately **excludes the bundled `libfontconfig`** so the host's copy parses the host's `/etc/fonts` configuration. Bundling the (older) build-machine fontconfig made the app print `invalid attribute 'xsi:nil'` warnings on every fontconfig file on newer Fedora-family distros (Bazzite, Fedora 45).

## CI / GitHub Releases

Workflow: `.github/workflows/build-and-release.yml` (in the `WEW-installer` repo).

- **Tag push** (`v*`, e.g. `git tag v0.1.0 && git push origin v0.1.0`) builds on Linux, macOS, Windows and creates/updates a GitHub Release with attached binaries:
  - `cpyte-installer-linux-x64`
  - `cpyte-installer-macos-arm64`
  - `cpyte-installer-windows-x64.exe`
- **Push to `main`** builds the three artifacts (Actions → run → Artifacts) without publishing a release.
- **Manual run**: Actions → "Build installer (PyInstaller) and release" → Run workflow.

## Notes

- **Home/User install** uses `pip install --user` when applicable.
- **System-wide install** may require admin/root depending on your Python/pip setup.
- If Python is installed during setup, open a new terminal (or restart the app) so the new PATH is picked up.
- After install, the final page can list/uninstall Cpyte-related packages from the same Python environment the installer runs in.
