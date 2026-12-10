from __future__ import annotations

import os
import platform
import shutil
import subprocess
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
    host_python_exe: str = ""
    host_pip_available: bool = True
    clang_found: str | None = None
    gcc_found: str | None = None
    brew_found: str | None = None
    apt_found: bool = False
    dnf_found: bool = False
    pacman_found: bool = False
    winget_found: bool = False
    choco_found: bool = False
    # Linux / immutable-distro details. All have defaults so callers that
    # construct a profile manually keep working.
    os_id: str = ""
    os_like: str = ""
    is_immutable: bool = False
    is_bazzite: bool = False
    rpm_ostree_found: bool = False
    vcpkg_found: bool = False
    gmp_header_found: bool = False
    mpfr_header_found: bool = False
    openssl_header_found: bool = False


def _read_os_release() -> dict[str, str]:
    p = Path("/etc/os-release")
    if not p.exists():
        return {}
    data: dict[str, str] = {}
    try:
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            data[k.strip()] = v
    except Exception:
        return {}
    return data


def _header_present(header: str) -> bool:
    """Best-effort check for a C header in common include locations."""
    env_var = {
        "gmp.h": "CPYTE_GMP_INCLUDE",
        "mpfr.h": "CPYTE_MPFR_INCLUDE",
    }.get(header)
    prefixes: list[Path] = []
    if env_var:
        v = os.environ.get(env_var)
        if v:
            prefixes.append(Path(v))
    for base in (
        "/usr",
        "/usr/local",
        "/opt/homebrew",
        "/home/linuxbrew/.linuxbrew",
        str(Path.home() / ".linuxbrew"),
    ):
        p = Path(base)
        prefixes.extend([
            p / "include",
            p / "opt" / header.removesuffix(".h") / "include",
        ])
    for prefix in prefixes:
        try:
            if (prefix / header).exists():
                return True
        except OSError:
            pass
    return False


def _brew_prefix() -> str | None:
    candidates = [
        shutil.which("brew"),
        "/home/linuxbrew/.linuxbrew/bin/brew",
        "/opt/homebrew/bin/brew",
        "/usr/local/bin/brew",
        str(Path.home() / ".linuxbrew" / "bin" / "brew"),
    ]
    for cand in candidates:
        if not cand:
            continue
        try:
            if Path(cand).is_file():
                return str(cand)
        except OSError:
            pass
    return None


def _find_clang() -> str | None:
    found = shutil.which("clang")
    if found:
        return found
    candidates = [
        Path.home() / ".local" / "bin" / "clang",
        Path("/home/linuxbrew/.linuxbrew/opt/llvm/bin/clang"),
        Path("/opt/homebrew/opt/llvm/bin/clang"),
        Path("/usr/local/opt/llvm/bin/clang"),
        Path("/usr/lib/llvm/bin/clang"),
    ]
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    llvm_root = Path(data) / "cpyte-installer" / "llvm"
    try:
        candidates.extend(sorted(llvm_root.glob("*/bin/clang")))
    except OSError:
        pass
    for cand in candidates:
        try:
            if cand.is_file():
                return str(cand)
        except OSError:
            pass
    return None


def detect_os() -> tuple[str, str]:
    sysname = platform.system().lower()
    if sysname == "windows":
        return "windows", f"Windows {platform.release()}"
    if sysname == "darwin":
        return "macos", f"macOS {platform.mac_ver()[0] or platform.release()}"
    if sysname == "linux":
        rel = _read_os_release()
        pretty = (rel.get("PRETTY_NAME") or "").strip()
        if not pretty:
            name = (rel.get("NAME") or "Linux").strip()
            version = (rel.get("VERSION") or rel.get("VERSION_ID") or "").strip()
            pretty = f"{name} {version}".strip()
        if pretty:
            return "linux", pretty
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

    clang_found = _find_clang()
    gcc_found = shutil.which("gcc") or shutil.which("cc")
    brew_found = _brew_prefix()
    apt_found = shutil.which("apt-get") is not None
    dnf_found = shutil.which("dnf") is not None
    pacman_found = shutil.which("pacman") is not None
    winget_found = shutil.which("winget") is not None
    choco_found = shutil.which("choco") is not None
    rpm_ostree_found = shutil.which("rpm-ostree") is not None
    vcpkg_found = shutil.which("vcpkg") is not None

    os_id = ""
    os_like = ""
    is_immutable = False
    is_bazzite = False
    if os_name == "linux":
        rel = _read_os_release()
        os_id = (rel.get("ID") or "").lower()
        os_like = (rel.get("ID_LIKE") or "").lower()
        is_bazzite = os_id == "bazzite" or "bazzite" in os_pretty.lower()
        is_immutable = bool(
            is_bazzite
            or "silverblue" in os_like
            or "kinoite" in os_like
            or rel.get("VARIANT_ID", "").lower() in {"silverblue", "kinoite", "bazzite"}
            or rel.get("OSTREE_VERSION")
        )

    pip_available = True
    try:
        import pip  # noqa: F401
    except Exception:
        pip_available = shutil.which("pip") is not None or shutil.which("pip3") is not None

    host_python_exe = sys.executable
    host_pip_available = pip_available
    if getattr(sys, "frozen", False):
        try:
            from installer.installer.hostpython import host_python

            host_python_exe = host_python()
        except Exception:
            host_python_exe = sys.executable
        try:
            proc = subprocess.run(
                [host_python_exe, "-m", "pip", "--version"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            host_pip_available = proc.returncode == 0
        except Exception:
            host_pip_available = False

    return SystemProfile(
        os_name=os_name,
        os_pretty=os_pretty,
        arch=arch,
        is_admin=is_admin,
        python_exe=sys.executable,
        pip_available=pip_available,
        host_python_exe=host_python_exe,
        host_pip_available=host_pip_available,
        clang_found=clang_found,
        gcc_found=gcc_found,
        brew_found=brew_found,
        apt_found=apt_found,
        dnf_found=dnf_found,
        pacman_found=pacman_found,
        winget_found=winget_found,
        choco_found=choco_found,
        os_id=os_id,
        os_like=os_like,
        is_immutable=is_immutable,
        is_bazzite=is_bazzite,
        rpm_ostree_found=rpm_ostree_found,
        vcpkg_found=vcpkg_found,
        gmp_header_found=_header_present("gmp.h"),
        mpfr_header_found=_header_present("mpfr.h"),
        openssl_header_found=_header_present("openssl/ssl.h"),
    )
