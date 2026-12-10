from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .catalog import InstallItem
from .hostpython import host_python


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


def run_cmd_stream(
    cmd: list[str],
    log: LogFn | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
) -> RunResult:
    """Like run_cmd, but streams combined stdout/stderr to the log live."""
    _log(log, "$ " + " ".join(_quote(a) for a in cmd))
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
        )
    except FileNotFoundError as e:
        _log(log, f"Error: command not found: {e}")
        return RunResult(ok=False, returncode=127, command=cmd)
    except Exception as e:
        _log(log, f"Error running command: {e}")
        return RunResult(ok=False, returncode=1, command=cmd)

    assert proc.stdout is not None
    for line in proc.stdout:
        _log(log, line.rstrip())
    rc = proc.wait()
    ok = rc == 0
    if not ok:
        _log(log, f"[exit code {rc}]")
    return RunResult(ok=ok, returncode=rc, command=cmd)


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

    cmd = [host_python(), "-m", "pip", "install", "--upgrade"]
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
    cmd = [host_python(), "-m", "pip", "uninstall", "-y", *pkgs]
    return run_cmd(cmd, log=log)


def list_installed_cpyte_related(log: LogFn | None = None) -> list[tuple[str, str]]:
    """Return (name, version) for installed packages related to Cpyte (host Python env)."""
    import json

    cmd = [host_python(), "-m", "pip", "list", "--format", "json"]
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


# ---------------------------------------------------------------------------
# Toolchain helpers: clang/LLVM + GMP/MPFR/OpenSSL
# ---------------------------------------------------------------------------

LLVM_RELEASES_API = "https://api.github.com/repos/llvm/llvm-project/releases"

_BREW_CANDIDATES = (
    "/home/linuxbrew/.linuxbrew/bin/brew",
    "/opt/homebrew/bin/brew",
    "/usr/local/bin/brew",
    str(Path.home() / ".linuxbrew" / "bin" / "brew"),
)

# LLVM tools that are useful to have on PATH after a per-user install.
_LLVM_TOOLS = (
    "clang",
    "clang++",
    "clang-cpp",
    "clang-cl",
    "llc",
    "opt",
    "lld",
    "ld.lld",
    "lli",
    "llvm-config",
    "llvm-ar",
    "llvm-as",
    "llvm-dis",
    "llvm-link",
    "llvm-nm",
    "llvm-objcopy",
    "llvm-ranlib",
    "llvm-strip",
)


def find_brew() -> str | None:
    """Locate Homebrew even when a GUI-launched process has a minimal PATH."""
    found = shutil.which("brew")
    if found:
        return found
    for cand in _BREW_CANDIDATES:
        try:
            if Path(cand).is_file():
                return cand
        except OSError:
            pass
    return None


def user_bin_dir() -> Path:
    """A per-user directory that is on PATH on most systems."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "cpyte-installer" / "bin"
    return Path.home() / ".local" / "bin"


def llvm_install_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "cpyte-installer" / "llvm"
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "cpyte-installer" / "llvm"


def detect_immutable_linux() -> bool:
    """True for Silverblue/Kinoite/Bazzite/CoreOS-style immutable systems."""
    try:
        if Path("/run/ostree-booted").exists():
            return True
    except OSError:
        pass
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    fields = {}
    for raw in text.splitlines():
        if "=" in raw and not raw.lstrip().startswith("#"):
            k, v = raw.split("=", 1)
            fields[k.strip()] = v.strip().strip('"').strip("'")
    os_id = fields.get("ID", "").lower()
    variant = fields.get("VARIANT_ID", "").lower()
    like = fields.get("ID_LIKE", "").lower()
    if os_id in {"bazzite", "silverblue", "kinoite", "coreos", "fedora-coreos", "bluefin", "aurora"}:
        return True
    if variant in {"silverblue", "kinoite", "bazzite", "coreos", "bluefin", "aurora"}:
        return True
    if "silverblue" in like or "kinoite" in like or "rpm-ostree" in like:
        return True
    return bool(fields.get("OSTREE_VERSION"))


def _privileged_prefix(is_admin: bool) -> tuple[list[str], str | None]:
    """Command prefix for system package managers, GUI-friendly when possible.

    ``pkexec`` opens the desktop polkit dialog, which works from a GUI process.
    ``sudo -n`` never prompts (a GUI has no terminal to prompt on).
    """
    if is_admin or (hasattr(os, "geteuid") and os.geteuid() == 0):
        return [], None
    if shutil.which("pkexec"):
        return ["pkexec"], None
    if shutil.which("sudo"):
        return (
            ["sudo", "-n"],
            "Using non-interactive sudo; if it fails, install the toolchain from a terminal or "
            "choose the per-user binary option.",
        )
    return [], "No pkexec/sudo found; system package installation will probably fail. Use per-user install."


def _env_with_path(extra: Iterable[Path | str]) -> dict[str, str]:
    env = dict(os.environ)
    sep = os.pathsep
    parts = [str(p) for p in extra if str(p)]
    current = env.get("PATH", "")
    env["PATH"] = sep.join(parts + [current]) if current else sep.join(parts)
    return env


def _find_clang_after(extra_dirs: Iterable[Path | str] = ()) -> str | None:
    env = _env_with_path(extra_dirs)
    for exe in ("clang", "clang.exe"):
        found = shutil.which(exe, path=env.get("PATH", ""))
        if found:
            return found
    # Per-user LLVM installs: <root>/<version>/bin/clang
    root = llvm_install_root()
    try:
        for cand in sorted(root.glob("*/bin/clang*")):
            if cand.is_file():
                return str(cand)
    except OSError:
        pass
    if os.name == "nt":
        for cand in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin" / "clang.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "LLVM" / "bin" / "clang.exe",
        ):
            if cand.is_file():
                return str(cand)
    return None


def _ensure_posix_path_entry(directory: Path, log: LogFn | None) -> None:
    """Add ``directory`` to the user's shell PATH (idempotent ~/.profile edit)."""
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    if str(directory) in path_entries:
        return
    profile = Path.home() / ".profile"
    marker = "# Added by Cpyte Installer: user-local binaries"
    block = (
        f"\n{marker}\n"
        'case ":$PATH:" in\n'
        f'    *":{directory}:"*) ;;\n'
        f'    *) export PATH="{directory}:$PATH" ;;\n'
        "esac\n"
    )
    try:
        existing = profile.read_text(encoding="utf-8", errors="replace") if profile.exists() else ""
        if marker not in existing:
            with profile.open("a", encoding="utf-8") as fh:
                fh.write(block)
            _log(log, f"Added {directory} to PATH in {profile} (open a new terminal to pick it up).")
    except OSError as e:
        _log(log, f"Could not update {profile}: {e}. Add {directory} to PATH manually.")


def _add_to_user_path_windows(directory: Path, log: LogFn | None) -> None:
    try:
        import winreg
    except ImportError:  # pragma: no cover - non-Windows
        _log(log, f"Add {directory} to PATH manually.")
        return
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Environment",
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        )
    except OSError as e:
        _log(log, f"Could not open user environment registry key: {e}")
        return
    try:
        try:
            current, _ = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current = ""
        entries = [e for e in str(current).split(";") if e]
        lowered = {e.lower() for e in entries}
        if str(directory).lower() not in lowered:
            entries.insert(0, str(directory))
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(entries))
            _log(log, f"Added {directory} to the user PATH (new terminals will see it).")
    except OSError as e:
        _log(log, f"Could not update user PATH: {e}")
    finally:
        winreg.CloseKey(key)


def _link_bin_dir(bin_dir: Path, log: LogFn | None) -> None:
    """Expose a tool directory on PATH without requiring shell restarts."""
    if not bin_dir.is_dir():
        return
    if os.name == "nt":
        _add_to_user_path_windows(bin_dir, log)
        return
    link_dir = user_bin_dir()
    try:
        link_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        _log(log, f"Could not create {link_dir}: {e}")
        return
    for name in _LLVM_TOOLS:
        src = bin_dir / name
        if not src.exists():
            continue
        dst = link_dir / name
        try:
            if dst.is_symlink() or dst.exists():
                if dst.is_symlink() and Path(os.readlink(dst)) == src:
                    continue
                # Do not clobber an unrelated real file the user owns.
                if not dst.is_symlink():
                    _log(log, f"Keeping existing {dst} (not a symlink).")
                    continue
                dst.unlink()
            dst.symlink_to(src)
        except OSError as e:
            _log(log, f"Could not link {dst}: {e}")
    _ensure_posix_path_entry(link_dir, log)


def _link_brew_llvm(brew: str, log: LogFn | None) -> None:
    try:
        prefix = subprocess.run(
            [brew, "--prefix", "llvm"], capture_output=True, text=True, timeout=30, check=False
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        prefix = ""
    if prefix and Path(prefix, "bin").is_dir():
        _log(log, f"Linking {prefix}/bin tools into {user_bin_dir()}…")
        _link_bin_dir(Path(prefix) / "bin", log)


def _fetch_llvm_release(log: LogFn | None) -> tuple[str, dict[str, str]]:
    wanted = os.environ.get("CPYTE_LLVM_VERSION", "").strip()
    if wanted:
        tag = wanted if wanted.startswith("llvmorg-") else f"llvmorg-{wanted}"
        url = f"{LLVM_RELEASES_API}/tags/{tag}"
    else:
        url = f"{LLVM_RELEASES_API}/latest"
    _log(log, f"Querying LLVM release info: {url}")
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "cpyte-installer", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.load(resp)
    tag = str(data.get("tag_name") or "")
    version = tag[len("llvmorg-") :] if tag.startswith("llvmorg-") else tag
    assets = {
        str(a.get("name")): str(a.get("browser_download_url"))
        for a in data.get("assets", [])
        if a.get("name") and a.get("browser_download_url")
    }
    if not version or not assets:
        raise RuntimeError("LLVM release metadata did not contain a version/assets")
    return version, assets


def _llvm_asset_name(version: str, os_name: str, arch: str) -> str | None:
    arch_l = (arch or "").lower()
    if os_name == "windows":
        a = "aarch64" if arch_l in {"arm64", "aarch64"} else "x86_64"
        return f"clang+llvm-{version}-{a}-pc-windows-msvc.tar.xz"
    if os_name == "linux":
        a = "ARM64" if arch_l in {"arm64", "aarch64"} else "X64"
        return f"LLVM-{version}-Linux-{a}.tar.xz"
    return None


def _download_file(url: str, dest: Path, log: LogFn | None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "cpyte-installer"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        read = 0
        last_reported = -1
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            read += len(chunk)
            if total:
                pct = int(read * 100 / total)
                if pct >= last_reported + 5:
                    last_reported = pct
                    _log(
                        log,
                        f"  … {pct:3d}%  ({read / (1024 * 1024):.0f} / {total / (1024 * 1024):.0f} MiB)",
                    )
            else:
                mib = int(read / (1024 * 1024))
                if mib != last_reported:
                    last_reported = mib
                    _log(log, f"  … {mib} MiB")
        _log(log, f"  Download complete: {read / (1024 * 1024):.0f} MiB")


def _extract_tarball(archive: Path, dest_dir: Path, log: LogFn | None) -> Path:
    _log(log, "Extracting archive (this can take a few minutes)…")
    with tarfile.open(archive, "r:xz") as tf:
        names = tf.getnames()
        tops = {n.split("/", 1)[0] for n in names if n}
        try:
            tf.extractall(dest_dir, filter="data")
        except TypeError:  # pragma: no cover - Python < 3.12
            tf.extractall(dest_dir)
    if len(tops) == 1:
        candidate = dest_dir / next(iter(tops))
        if candidate.is_dir():
            return candidate
    for child in dest_dir.iterdir():
        if child.is_dir() and (child / "bin").is_dir():
            return child
    raise RuntimeError("Could not find an extracted LLVM directory in the archive")


def install_llvm_binary(
    os_name: str,
    arch: str,
    log: LogFn | None = None,
    version: str | None = None,
) -> RunResult:
    """Download the official LLVM/clang binary tarball and install it per-user.

    Used for immutable Linux distros (Bazzite/Silverblue/Kinoite/CoreOS) and as
    a fallback when no package manager is usable. Never needs admin rights.
    """
    if os_name not in {"linux", "windows"}:
        _log(log, f"No binary fallback for OS {os_name!r}.")
        return RunResult(ok=False, returncode=1, command=[])

    root = llvm_install_root()
    root.mkdir(parents=True, exist_ok=True)

    if version:
        ver = version
        assets: dict[str, str] = {}
    else:
        try:
            ver, assets = _fetch_llvm_release(log)
        except Exception as e:
            _log(log, f"Could not query the LLVM release feed: {e}")
            return RunResult(ok=False, returncode=1, command=[])

    target = root / ver
    if (target / "bin").is_dir():
        _log(log, f"LLVM {ver} already present in {target}; reusing it.")
        _link_bin_dir(target / "bin", log)
        return RunResult(ok=True, returncode=0, command=[])

    asset_name = _llvm_asset_name(ver, os_name, arch)
    if not asset_name:
        return RunResult(ok=False, returncode=1, command=[])

    url = assets.get(asset_name)
    if not url:
        # Pinned version without release metadata: derive the GitHub URL.
        tag = f"llvmorg-{ver}"
        url = f"https://github.com/llvm/llvm-project/releases/download/{tag}/{asset_name}"
        _log(log, f"Release asset list missing {asset_name}; using {url}")
    else:
        _log(log, f"Selected asset: {asset_name}")

    tmp_dir = Path(tempfile.mkdtemp(prefix="cpyte-llvm-"))
    archive = tmp_dir / asset_name
    try:
        _log(log, "Downloading the official LLVM/clang build (this is large: ~1.2-2 GiB)…")
        _download_file(url, archive, log)
        extracted = _extract_tarball(archive, tmp_dir / "extract", log)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(extracted), str(target))
        _log(log, f"Installed LLVM {ver} into {target}")
        _link_bin_dir(target / "bin", log)
        return RunResult(ok=True, returncode=0, command=[])
    except Exception as e:
        _log(log, f"LLVM binary install failed: {e}")
        return RunResult(ok=False, returncode=1, command=[])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _linux_pm_install(
    pm: str,
    prefix: list[str],
    install_libs: bool,
    log: LogFn | None,
) -> RunResult:
    if pm == "apt-get":
        libs = ["libgmp-dev", "libmpfr-dev", "libssl-dev"] if install_libs else []
        update = run_cmd_stream(prefix + ["apt-get", "update"], log=log)
        if not update.ok:
            _log(log, "apt-get update failed; continuing with the install attempt…")
        return run_cmd_stream(
            prefix + ["apt-get", "install", "-y", "clang", "llvm", *libs], log=log
        )
    if pm == "dnf":
        libs = ["gmp-devel", "mpfr-devel", "openssl-devel"] if install_libs else []
        return run_cmd_stream(
            prefix + ["dnf", "install", "-y", "clang", "llvm", *libs], log=log
        )
    if pm == "pacman":
        libs = ["gmp", "mpfr", "openssl"] if install_libs else []
        return run_cmd_stream(
            prefix + ["pacman", "-Sy", "--needed", "--noconfirm", "clang", "llvm", *libs],
            log=log,
        )
    return RunResult(ok=False, returncode=1, command=[])


def _finalize_clang(log: LogFn | None, extra_dirs: Iterable[Path | str] = ()) -> RunResult:
    clang = _find_clang_after(extra_dirs)
    if not clang:
        _log(log, "clang was not found on PATH after the install attempt.")
        return RunResult(ok=False, returncode=1, command=[])
    _log(log, f"clang is now available: {clang}")
    ver = run_cmd([clang, "--version"], log=log, env=_env_with_path(extra_dirs))
    if not ver.ok:
        _log(log, "clang exists but `clang --version` failed; check the installation.")
    return RunResult(ok=True, returncode=0, command=[clang, "--version"])


def attempt_install_system_toolchain(
    os_name: str,
    is_admin: bool,
    log: LogFn | None = None,
    *,
    scope: str = "user",
    install_libs: bool = True,
    allow_binary_fallback: bool = True,
    is_immutable: bool = False,
    os_id: str = "",
) -> RunResult:
    """Best-effort install of clang/LLVM (+ GMP/MPFR/OpenSSL dev libs).

    Strategy:
      * Linux, mutable distro, root/system scope: apt/dnf/pacman via pkexec/sudo.
      * Linux, immutable distro (Bazzite/Silverblue/...): rpm-ostree only when
        explicitly system-scoped and privileged, otherwise per-user Homebrew,
        then the official LLVM binary tarball linked into ``~/.local/bin``.
      * Linux, non-root user scope: Homebrew or the official LLVM binary.
      * macOS: Homebrew.
      * Windows: winget, then choco, then the official LLVM binary + user PATH.
    """
    _log(log, f"Toolchain install: OS={os_name} scope={scope} admin/root={is_admin}")

    if os_name == "linux":
        immutable = is_immutable or detect_immutable_linux()
        brew = find_brew()
        prefix, priv_note = _privileged_prefix(is_admin)
        if priv_note:
            _log(log, "Note: " + priv_note)
        if immutable:
            _log(log, "Immutable OS detected (Bazzite/Silverblue/Kinoite/CoreOS).")
            _log(
                log,
                "System packages there require `sudo rpm-ostree install ...` and a reboot, "
                "so per-user installation is used by default.",
            )

        # 1) System package manager (mutable distros only).
        if not immutable:
            for pm in ("apt-get", "dnf", "pacman"):
                if not shutil.which(pm):
                    continue
                if is_admin or scope == "system" or (hasattr(os, "geteuid") and os.geteuid() == 0):
                    _log(log, f"Trying {pm} (system-wide)…")
                    res = _linux_pm_install(pm, prefix, install_libs, log)
                    if res.ok:
                        return _finalize_clang(log)
                    _log(log, f"{pm} install failed; continuing with other options…")
                else:
                    _log(
                        log,
                        f"{pm} is available but system packages need root; "
                        "trying a per-user install instead (select 'System-wide' to use it).",
                    )
                break

        # 2) rpm-ostree for explicitly system-scoped installs on immutable OSes.
        if immutable and scope == "system" and shutil.which("rpm-ostree"):
            if is_admin or (hasattr(os, "geteuid") and os.geteuid() == 0):
                libs = ["gmp-devel", "mpfr-devel", "openssl-devel"] if install_libs else []
                _log(log, "Layering clang with rpm-ostree (requires a reboot afterwards)…")
                res = run_cmd_stream(
                    ["rpm-ostree", "install", "clang", "llvm", *libs], log=log
                )
                if res.ok:
                    _log(log, "rpm-ostree layering succeeded. Reboot to make clang available.")
                    return RunResult(ok=True, returncode=0, command=res.command)
            else:
                _log(log, "rpm-ostree needs root; falling back to a per-user install.")

        # 3) Per-user Homebrew (works on immutable distros, no admin).
        if brew:
            pkgs = ["llvm"] + (["gmp", "mpfr", "openssl"] if install_libs else [])
            _log(log, f"Trying Homebrew at {brew}: {' '.join(pkgs)}")
            res = run_cmd_stream([brew, "install", *pkgs], log=log)
            if res.ok:
                _link_brew_llvm(brew, log)
                return _finalize_clang(log, [user_bin_dir()])
            _log(log, "Homebrew install failed; continuing…")

        # 4) Official LLVM binary tarball (per-user, no admin, no reboot).
        if allow_binary_fallback:
            _log(log, "Falling back to the official LLVM binary release (per-user install)…")
            res = install_llvm_binary("linux", platform.machine(), log=log)
            if res.ok:
                return _finalize_clang(log, [user_bin_dir()])

        _log(
            log,
            "Could not install clang automatically. Install it manually, then re-check.",
        )
        if immutable:
            _log(
                log,
                "Manual options on Bazzite/Silverblue:\n"
                "  - user-level: brew install llvm gmp mpfr openssl\n"
                "  - system:     sudo rpm-ostree install clang llvm gmp-devel mpfr-devel openssl-devel && sudo systemctl reboot\n"
                "  - binary:     download the LLVM Linux tarball from https://github.com/llvm/llvm-project/releases",
            )
        return RunResult(ok=False, returncode=1, command=[])

    if os_name == "macos":
        brew = find_brew()
        if not brew:
            _log(log, "Homebrew not found. Install it from https://brew.sh, then run:")
            _log(log, "  brew install llvm gmp mpfr openssl")
            _log(log, "`xcode-select --install` also provides Apple clang.")
            return RunResult(ok=False, returncode=1, command=[])
        pkgs = ["llvm"] + (["gmp", "mpfr", "openssl"] if install_libs else [])
        _log(log, f"Trying Homebrew at {brew}: {' '.join(pkgs)}")
        res = run_cmd_stream([brew, "install", *pkgs], log=log)
        if res.ok:
            _link_brew_llvm(brew, log)
            return _finalize_clang(log, [user_bin_dir()])
        return res

    if os_name == "windows":
        if shutil.which("winget"):
            _log(log, "Trying: winget install -e --id LLVM.LLVM (may show a UAC prompt).")
            res = run_cmd_stream(
                [
                    "winget",
                    "install",
                    "-e",
                    "--id",
                    "LLVM.LLVM",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ],
                log=log,
            )
            if res.ok or _find_clang_after([user_bin_dir()]):
                if install_libs:
                    _install_windows_libs(log)
                return _finalize_clang(log, [user_bin_dir()])
            _log(log, "winget failed; continuing…")
        if shutil.which("choco"):
            res = run_cmd_stream(["choco", "install", "llvm", "-y"], log=log)
            if res.ok or _find_clang_after([user_bin_dir()]):
                if install_libs:
                    _install_windows_libs(log)
                return _finalize_clang(log, [user_bin_dir()])
            _log(log, "choco failed; continuing…")
        if allow_binary_fallback:
            _log(log, "Falling back to the official LLVM binary release (per-user install)…")
            res = install_llvm_binary("windows", platform.machine(), log=log)
            if res.ok:
                if install_libs:
                    _install_windows_libs(log)
                return _finalize_clang(log, [user_bin_dir()])
        _log(
            log,
            "No winget/choco and the binary fallback failed. Install LLVM/clang manually from "
            "https://github.com/llvm/llvm-project/releases and add its bin directory to PATH.",
        )
        return RunResult(ok=False, returncode=1, command=[])

    _log(log, "Unsupported OS for automatic toolchain install.")
    return RunResult(ok=False, returncode=1, command=[])


def _find_python() -> str | None:
    for name in ("python3", "python"):
        p = shutil.which(name)
        if not p:
            continue
        try:
            r = subprocess.run(
                [p, "-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if r.returncode == 0:
                return p
        except Exception:
            continue
    py_launcher = shutil.which("py")
    if py_launcher:
        try:
            r = subprocess.run(
                [py_launcher, "-3", "-c", "import sys; print(sys.executable)"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip()
        except Exception:
            pass
    return None


def _finalize_python(log: LogFn | None) -> RunResult:
    py = _find_python()
    if not py:
        _log(log, "Python was not found on PATH after the install attempt.")
        _log(log, "If you just installed it, open a new terminal so PATH updates are visible.")
        return RunResult(ok=False, returncode=1, command=[])
    _log(log, f"Python is now available: {py}")
    ver = run_cmd([py, "--version"], log=log)
    pip_ver = run_cmd([py, "-m", "pip", "--version"], log=log)
    if not pip_ver.ok:
        _log(log, "pip was not detected for this Python. You may need to install/upgrade pip.")
    return RunResult(ok=True, returncode=0, command=[py, "--version"])


def attempt_install_python(
    os_name: str,
    is_admin: bool,
    log: LogFn | None = None,
    *,
    scope: str = "user",
    is_immutable: bool = False,
) -> RunResult:
    """Best-effort install of Python 3 (>=3.11) + pip."""
    existing = _find_python()
    if existing:
        _log(log, f"Python already available: {existing}")
        run_cmd([existing, "--version"], log=log)
        return RunResult(ok=True, returncode=0, command=[existing, "--version"])

    if os_name == "linux":
        prefix, err = _privileged_prefix(is_admin)
        pm = (
            "apt-get" if shutil.which("apt-get") else
            "dnf" if shutil.which("dnf") else
            "pacman" if shutil.which("pacman") else
            None
        )

        if pm and scope == "system" and not is_immutable:
            if err and not is_admin:
                _log(log, err)
            else:
                use_prefix = prefix if prefix is not None else []
                if pm == "apt-get":
                    run_cmd_stream(use_prefix + ["apt-get", "update"], log=log)
                    res = run_cmd_stream(
                        use_prefix + ["apt-get", "install", "-y", "python3", "python3-pip", "python3-venv"],
                        log=log,
                    )
                elif pm == "dnf":
                    res = run_cmd_stream(
                        use_prefix + ["dnf", "install", "-y", "python3", "python3-pip"],
                        log=log,
                    )
                else:
                    res = run_cmd_stream(
                        use_prefix + ["pacman", "-Sy", "--needed", "--noconfirm", "python", "python-pip"],
                        log=log,
                    )
                if res.ok or _find_python():
                    return _finalize_python(log)
                _log(log, "System package-manager Python install failed; trying a per-user fallback…")

        if is_immutable and shutil.which("rpm-ostree") and scope == "system" and is_admin:
            res = run_cmd_stream(["rpm-ostree", "install", "-y", "python3", "python3-pip"], log=log)
            if res.ok:
                _log(log, "Python installed via rpm-ostree. A reboot may be required.")
                return RunResult(ok=True, returncode=0, command=["rpm-ostree"])

        brew = find_brew()
        if brew:
            _log(log, f"Trying Homebrew: {brew} install python")
            res = run_cmd_stream([brew, "install", "python"], log=log)
            if res.ok or _find_python():
                return _finalize_python(log)
            _log(log, "Homebrew Python install failed; continuing…")

        _log(log, "Could not install Python automatically.")
        _log(log, "Manual options:")
        _log(log, "  - Linux: install python3/python3-pip with your package manager")
        _log(log, "  - Any:   download from https://www.python.org/downloads/")
        return RunResult(ok=False, returncode=1, command=[])

    if os_name == "macos":
        brew = find_brew()
        if brew:
            _log(log, f"Trying Homebrew: {brew} install python")
            res = run_cmd_stream([brew, "install", "python"], log=log)
            if res.ok or _find_python():
                return _finalize_python(log)
        _log(log, "Could not install Python automatically.")
        _log(log, "Install Homebrew (https://brew.sh) then run: brew install python")
        _log(log, "Or download Python from https://www.python.org/downloads/macos/")
        return RunResult(ok=False, returncode=1, command=[])

    if os_name == "windows":
        if shutil.which("winget"):
            for pkg_id in ("Python.Python.3.13", "Python.Python.3.12", "Python.Python.3"):
                _log(log, f"Trying: winget install -e --id {pkg_id}")
                res = run_cmd_stream(
                    [
                        "winget", "install", "-e", "--id", pkg_id,
                        "--accept-package-agreements", "--accept-source-agreements",
                    ],
                    log=log,
                )
                if res.ok or _find_python():
                    return _finalize_python(log)
            _log(log, "winget Python install attempts failed; continuing…")
        if shutil.which("choco"):
            _log(log, "Trying: choco install python -y")
            res = run_cmd_stream(["choco", "install", "python", "-y"], log=log)
            if res.ok or _find_python():
                return _finalize_python(log)
        _log(log, "Could not install Python automatically.")
        _log(log, "Download Python from https://www.python.org/downloads/windows/")
        _log(log, "Or install with: winget install -e --id Python.Python.3.12")
        return RunResult(ok=False, returncode=1, command=[])

    _log(log, "Unsupported OS for automatic Python install.")
    return RunResult(ok=False, returncode=1, command=[])


def _install_windows_libs(log: LogFn | None) -> None:
    """Best-effort GMP/MPFR/OpenSSL dev libraries on Windows via vcpkg."""
    vcpkg = shutil.which("vcpkg")
    if not vcpkg:
        _log(
            log,
            "GMP/MPFR/OpenSSL dev libraries on Windows usually come from vcpkg or MSYS2.\n"
            "  vcpkg install gmp:x64-windows mpfr:x64-windows openssl:x64-windows\n"
            "Then set CPYTE_GMP_INCLUDE / CPYTE_MPFR_INCLUDE to vcpkg's include directory.",
        )
        return
    res = run_cmd_stream(
        [vcpkg, "install", "gmp:x64-windows", "mpfr:x64-windows", "openssl:x64-windows"],
        log=log,
    )
    if res.ok:
        _log(
            log,
            "vcpkg packages installed. Point CPYTE_GMP_INCLUDE / CPYTE_MPFR_INCLUDE at "
            "`vcpkg\\installed\\x64-windows\\include` and add its `bin` directory to PATH.",
        )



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

