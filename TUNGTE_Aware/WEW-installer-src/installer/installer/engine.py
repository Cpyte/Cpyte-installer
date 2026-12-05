from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .catalog import InstallItem


LogFn = Callable[[str], None]


@dataclass
class RunResult:
    ok: bool
    returncode: int
    command: list[str]


def _log(log: LogFn | None, msg: str) -> None:
    if log:
        log(msg)
    else:
        print(msg)


def run_cmd(
    cmd: list[str],
    log: LogFn | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
) -> RunResult:
    _log(log, "$ " + " ".join(_quote(a) for a in cmd))
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            text=True,
            capture_output=True,
        )
    except FileNotFoundError as e:
        _log(log, f"Error: command not found: {e}")
        return RunResult(ok=False, returncode=127, command=cmd)
    except Exception as e:
        _log(log, f"Error running command: {e}")
        return RunResult(ok=False, returncode=1, command=cmd)

    if proc.stdout:
        _log(log, proc.stdout.rstrip())
    if proc.stderr:
        _log(log, proc.stderr.rstrip())

    ok = proc.returncode == 0
    if not ok:
        _log(log, f"[exit code {proc.returncode}]")
    return RunResult(ok=ok, returncode=proc.returncode, command=cmd)


def _quote(s: str) -> str:
    if not s:
        return '""'
    if any(c in s for c in " \t\"'"):
        return '"' + s.replace('"', '\\"') + '"'
    return s


def pip_install_specs(
    specs: Iterable[str],
    scope: str,
    log: LogFn | None = None,
    extra_index_url: str | None = None,
) -> RunResult:
    """Install Python packages via pip. scope: 'user' or 'system'."""
    spec_list = [s for s in specs if s.strip()]
    if not spec_list:
        return RunResult(ok=True, returncode=0, command=[])

    cmd = [sys.executable, "-m", "pip", "install", "--upgrade"]
    if scope == "user":
        cmd.append("--user")
    elif scope != "system":
        raise ValueError(f"Unknown scope: {scope!r}")

    if extra_index_url:
        cmd.extend(["--extra-index-url", extra_index_url])

    cmd.extend(spec_list)
    return run_cmd(cmd, log=log)


def pip_uninstall_packages(packages: Iterable[str], log: LogFn | None = None) -> RunResult:
    pkgs = [p for p in packages if p.strip()]
    if not pkgs:
        return RunResult(ok=True, returncode=0, command=[])
    cmd = [sys.executable, "-m", "pip", "uninstall", "-y", *pkgs]
    return run_cmd(cmd, log=log)


def list_installed_cpyte_related(log: LogFn | None = None) -> list[tuple[str, str]]:
    """Return (name, version) for installed packages that look related (this Python env)."""
    import json

    cmd = [sys.executable, "-m", "pip", "list", "--format", "json"]
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    except Exception as e:
        _log(log, f"Could not list installed packages via pip: {e}")
        return []
    if proc.returncode != 0:
        _log(log, (proc.stderr or "pip list failed").strip())
        return []
    try:
        rows = json.loads(proc.stdout or "[]")
    except Exception as e:
        _log(log, f"Could not parse pip list JSON: {e}")
        return []

    related = []
    for r in rows:
        name = str(r.get("name", ""))
        ver = str(r.get("version", ""))
        lower = name.lower()
        if (
            lower == "cpyte"
            or lower == "cpyte-cpm"
            or "cpyte" in lower
            or lower.startswith("cpyte-")
        ):
            related.append((name, ver))
    related.sort(key=lambda x: x[0].lower())
    return related


def cpm_command_available() -> str | None:
    return _which("cpm")


def _which(name: str) -> str | None:
    from shutil import which

    return which(name)


def run_cpm_add(
    cpm_spec: str,
    project_dir: Path,
    log: LogFn | None = None,
) -> RunResult:
    cpm = cpm_command_available()
    if not cpm:
        _log(log, "Error: `cpm` not found on PATH. Install CPM (cpyte-cpm) first.")
        return RunResult(ok=False, returncode=127, command=["cpm"])
    cmd = [cpm, "add", cpm_spec]
    return run_cmd(cmd, log=log, cwd=project_dir)


def attempt_install_system_toolchain(
    os_name: str,
    is_admin: bool,
    log: LogFn | None = None,
) -> RunResult:
    """Best-effort install of clang + GMP/MPFR dev libs. May require admin/sudo."""
    _log(log, f"Attempting toolchain install for OS={os_name} (admin/root={is_admin})")

    if os_name == "linux":
        if shutil.which("apt-get"):
            if not is_admin:
                _log(log, "Note: apt-get typically needs sudo; commands will be run with sudo if available.")
            sudo = ["sudo"] if (not is_admin and shutil.which("sudo")) else (["sudo"] if is_admin and shutil.which("sudo") else [])
            # Try common package names (Debian/Ubuntu style)
            cmds = [
                sudo + ["apt-get", "update"],
                sudo + ["apt-get", "install", "-y", "clang", "llvm", "libgmp-dev", "libmpfr-dev"],
            ]
            for c in cmds:
                res = run_cmd(c, log=log)
                if not res.ok and c[1:3] == ["apt-get", "update"]:
                    _log(log, "apt-get update failed; continuing with install attempt...")
                    continue
                if not res.ok:
                    return res
            return RunResult(ok=True, returncode=0, command=cmds[-1])
        if shutil.which("dnf"):
            if not is_admin and shutil.which("sudo"):
                base = ["sudo"]
            elif is_admin or shutil.which("sudo"):
                base = ["sudo"]
            else:
                base = []
            res = run_cmd(base + ["dnf", "install", "-y", "clang", "llvm", "gmp-devel", "mpfr-devel"], log=log)
            return res
        if shutil.which("pacman"):
            base = ["sudo"] if (shutil.which("sudo") and not is_admin) else []
            res = run_cmd(base + ["pacman", "-Sy", "--noconfirm", "clang", "llvm", "gmp", "mpfr"], log=log)
            return res
        _log(log, "No supported Linux package manager found (apt-get/dnf/pacman). Install clang + GMP/MPFR manually.")
        return RunResult(ok=False, returncode=1, command=[])

    if os_name == "macos":
        brew = shutil.which("brew")
        if not brew:
            _log(log, "Homebrew not found. Install Homebrew first, then run: brew install llvm gmp mpfr openssl")
            return RunResult(ok=False, returncode=1, command=[])
        res = run_cmd([brew, "install", "llvm", "gmp", "mpfr", "openssl"], log=log)
        return res

    if os_name == "windows":
        if shutil.which("winget"):
            _log(log, "Attempting: winget install -e --id LLVM.LLVM (may require confirmation).")
            res = run_cmd(["winget", "install", "-e", "--id", "LLVM.LLVM", "--accept-package-agreements", "--accept-source-agreements"], log=log)
            if not res.ok:
                _log(log, "winget failed. You can also try: choco install llvm  (and install GMP/MPFR via vcpkg/MSYS2).")
            return res
        if shutil.which("choco"):
            res = run_cmd(["choco", "install", "llvm", "-y"], log=log)
            return res
        _log(log, "No winget/choco found. Install LLVM/Clang manually from https://releases.llvm.org/ and GMP/MPFR (e.g. vcpkg/MSYS2).")
        return RunResult(ok=False, returncode=1, command=[])

    _log(log, "Unsupported OS for automatic toolchain install.")
    return RunResult(ok=False, returncode=1, command=[])
