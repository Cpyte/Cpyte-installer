# Cpyte Ecosystem Installer (GUI)

One-shot, PyInstaller-friendly GUI installer for the Cpyte ecosystem. Installs from **network registries** (PyPI, CPM registry defaults). Can also run after installation as a **version manager / cleanup utility**.

## Features

- Cross-platform: Windows, Linux, macOS (Qt via PyQt6)
- Install scope: **Home/User** (no admin) vs **System-wide** (may require elevation)
- Selectable components:
  - Cpyte compiler (`cpyte`, provides `cpy`)
  - CPM package manager (`cpyte-cpm`, provides `cpm`)
  - Optional CPM packages (e.g. `@std/math`, `@std/random`) from the Cpyte registry
- Built-in **Manager** tab (post-install): inspect installed Python packages and uninstall selected items
- Toolchain notes for **clang/LLVM**, **GMP**, **MPFR**, and **OpenSSL** (shown per OS)

> This installer does **not** bundle proprietary compilers/libraries. It guides and optionally helps install via system package managers or official downloads (network required).

## Run from source

```bash
cd TUNGTE_Aware/WEW-installer-src
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -e ".[build]"
cpyte-installer
```

## Build a one-file binary (PyInstaller)

Example (run on the target OS):

```bash
pyinstaller --noconfirm --onefile --windowed --name cpyte-installer \
  --collect-all installer \
  installer/app.py
```

Artifacts appear in `dist/`.

## Notes

- Home/User installs use `pip install --user` (when applicable) and user `PATH` guidance.
- System installs may require administrator/root privileges depending on your Python/pip setup.
