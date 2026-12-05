from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolchainHints:
    title: str
    body: str
    commands: list[str]


def hints_for_os(
    os_name: str,
    *,
    os_id: str = "",
    is_immutable: bool = False,
    brew_path: str | None = None,
) -> ToolchainHints:
    if os_name == "windows":
        return ToolchainHints(
            title="Toolchain (Windows)",
            body=(
                "Cpyte needs a C compiler for JIT/AOT in practice (clang preferred). "
                "You also need GMP and MPFR for big numeric operations in many builds.\n\n"
                "Recommended paths:\n"
                "- Install LLVM/Clang (winget, choco, or the official LLVM release zip).\n"
                "- OpenSSL may be required for some stdlib/crypto features depending on packages.\n"
                "The auto-install button tries winget first, then choco, then downloads the "
                "official LLVM binary into %LOCALAPPDATA%\\cpyte-installer and adds it to PATH.\n"
                "- GMP/MPFR dev libraries usually come from vcpkg or MSYS2. Set "
                "CPYTE_GMP_INCLUDE / CPYTE_MPFR_INCLUDE to the vcpkg include directory.\n"
                "- The auto-install button can run `vcpkg install` when vcpkg is on PATH."
            ),
            commands=[
                "winget install LLVM.LLVM",
                "# or: choco install llvm",
                "vcpkg install gmp:x64-windows mpfr:x64-windows openssl:x64-windows",
                "python -m pip install --upgrade pip",
            ],
        )
    if os_name == "macos":
        return ToolchainHints(
            title="Toolchain (macOS)",
            body=(
                "Cpyte uses clang/LLVM via the system toolchain. GMP/MPFR are typically installed via Homebrew.\n\n"
                "Notes:\n"
                "- `xcode-select --install` provides Apple clang.\n"
                "- llvmlite wheels must be compatible with your LLVM/clang pair (see project notes).\n"
                "- GMP/MPFR: `brew install gmp mpfr`.\n"
                "- The auto-install button runs `brew install llvm gmp mpfr openssl` and links "
                "the Homebrew LLVM tools into ~/.local/bin so they are on PATH."
            ),
            commands=[
                "xcode-select --install",
                "brew install llvm gmp mpfr openssl",
                "python3 -m pip install --upgrade pip",
            ],
        )
    if os_name == "linux" and (is_immutable or os_id in {"bazzite", "silverblue", "kinoite", "coreos"}):
        return ToolchainHints(
            title="Toolchain (Linux — immutable OS detected)",
            body=(
                "This system looks immutable (Bazzite/Silverblue/Kinoite/CoreOS). `dnf install` "
                "does not work there, and `rpm-ostree install` only takes effect after a reboot.\n\n"
                "Recommended per-user paths (no reboot, no admin):\n"
                "- Homebrew (if installed): `brew install llvm gmp mpfr openssl`.\n"
                "- Official LLVM tarball from github.com/llvm/llvm-project/releases, extracted "
                "into ~/.local/share/cpyte-installer/llvm and linked into ~/.local/bin.\n"
                "- System-wide (reboot required): `sudo rpm-ostree install clang llvm "
                "gmp-devel mpfr-devel openssl-devel` then reboot.\n\n"
                "The auto-install button uses per-user Homebrew first, then the official LLVM "
                "binary. Cpyte finds GMP/MPFR headers through `brew --prefix`, so the Homebrew "
                "packages are enough — no CPYTE_* environment variables needed."
            ),
            commands=[
                "# user-level, no reboot:",
                "brew install llvm gmp mpfr openssl",
                "# system-wide, reboot required:",
                "sudo rpm-ostree install clang llvm gmp-devel mpfr-devel openssl-devel",
                "# official binary (if Homebrew is not available):",
                "https://github.com/llvm/llvm-project/releases",
            ],
        )
    if os_name == "linux":
        extra = f"\nHomebrew detected at: {brew_path}" if brew_path else ""
        return ToolchainHints(
            title="Toolchain (Linux)",
            body=(
                "Cpyte typically needs clang (or a compatible compiler setup), plus GMP/MPFR dev packages.\n\n"
                "On Debian/Ubuntu: `clang`, `llvm`, `libgmp-dev`, `libmpfr-dev`, `libssl-dev`.\n"
                "On Fedora: `clang`, `llvm`, `gmp-devel`, `mpfr-devel`, `openssl-devel`.\n"
                "On Arch: `clang`, `llvm`, `gmp`, `mpfr`, `openssl`.\n\n"
                "The auto-install button uses the system package manager with pkexec (desktop "
                "password dialog) when elevated rights are needed, or a per-user Homebrew / "
                "official LLVM binary install when you choose Home/User scope." + extra
            ),
            commands=[
                "# Debian/Ubuntu: sudo apt install clang llvm libgmp-dev libmpfr-dev libssl-dev",
                "# Fedora: sudo dnf install clang llvm gmp-devel mpfr-devel openssl-devel",
                "# Arch: sudo pacman -S clang llvm gmp mpfr openssl",
                "python3 -m pip install --upgrade pip",
            ],
        )
    return ToolchainHints(
        title="Toolchain",
        body=(
            "Install a C compiler (clang recommended), GMP, MPFR, and OpenSSL as needed for your packages. "
            "Refer to the Cpyte README and docs for the current requirements."
        ),
        commands=["python -m pip install --upgrade pip"],
    )
