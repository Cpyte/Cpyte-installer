from __future__ import annotations

import os
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SystemProfile:
    os_name: str  # "windows" | "linux" | "macos" | "unknown"
    os_pretty: str
    arch: str
    is_admin: bool
    python_exe: str
    pip_available: bool
    clang_found: str | None
    gcc_found: str | None
    brew_found: str | None
    apt_found: bool
    dnf_found: bool
    pacman_found: bool
    winget_found: bool
    choco_found: bool


def detect_os() -> tuple[str, str]:
    sysname = platform.system().lower()
    if sysname == "windows":
        return "windows", f"Windows {platform.release()}"
    if sysname == "darwin":
        return "macos", f"macOS {platform.mac_ver()[0] or platform.release()}"
    if sysname == "linux":
        try:
            import distro  # type: ignore

            return "linux", f"{distro.name()} {distro.version()}".strip()
        except Exception:
            return "linux", "Linux"
    return "unknown", platform.platform()


def _is_admin() -> bool:
    if os.name == "nt":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        except Exception:
            return False
    try:
        return os.geteuid() == 0  # type: ignore[attr-defined]
    except Exception:
        return False


def collect_system_profile() -> SystemProfile:
    os_name, os_pretty = detect_os()
    arch = platform.machine() or "unknown"
    is_admin = _is_admin()

    clang_found = shutil.which("clang")
    gcc_found = shutil.which("gcc") or shutil.which("cc")
    brew_found = shutil.which("brew")
    apt_found = shutil.which("apt-get") is not None
    dnf_found = shutil.which("dnf") is not None
    pacman_found = shutil.which("pacman") is not None
    winget_found = shutil.which("winget") is not None
    choco_found = shutil.which("choco") is not None

    pip_available = True
    try:
        import pip  # noqa: F401
    except Exception:
        pip_available = shutil.which("pip") is not None or shutil.which("pip3") is not None

    return SystemProfile(
        os_name=os_name,
        os_pretty=os_pretty,
        arch=arch,
        is_admin=is_admin,
        python_exe=sys.executable,
        pip_available=pip_available,
        clang_found=clang_found,
        gcc_found=gcc_found,
        brew_found=brew_found,
        apt_found=apt_found,
        dnf_found=dnf_found,
        pacman_found=pacman_found,
        winget_found=winget_found,
        choco_found=choco_found,
    )
