from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolchainHints:
    title: str
    body: str
    commands: list[str]


def hints_for_os(os_name: str) -> ToolchainHints:
    if os_name == "windows":
        return ToolchainHints(
            title="Toolchain (Windows)",
            body=(
                "Cpyte needs a C compiler for JIT/AOT in practice (clang preferred). "
                "You also need GMP and MPFR for big numeric operations in many builds.\n\n"
                "Recommended paths:\n"
                "- Install LLVM/Clang (from llvm.org or via winget/choco if available).\n"
                "- Install GMP/MPFR (common via vcpkg/MSYS2). Ensure headers/libs are on include/lib paths "
                "or set CPYTE_GMP_INCLUDE / CPYTE_MPFR_INCLUDE when building native code that links them.\n"
                "- OpenSSL may be required for some stdlib/crypto features depending on packages."
            ),
            commands=[
                "winget install LLVM.LLVM",
                "# or: choco install llvm",
                "python -m pip install --upgrade pip",
            ],
        )
    if os_name == "macos":
        return ToolchainHints(
            title="Toolchain (macOS)",
            body=(
                "Cpyte uses clang/LLVM via the system toolchain. GMP/MPFR are typically installed via Homebrew.\n\n"
                "Notes:\n"
                "- `xcode-select --install` provides clang.\n"
                "- llvmlite wheels must be compatible with your LLVM/clang pair (see project notes).\n"
                "- GMP/MPFR: `brew install gmp mpfr`."
            ),
            commands=[
                "xcode-select --install",
                "brew install llvm gmp mpfr openssl",
                "python3 -m pip install --upgrade pip",
            ],
        )
    if os_name == "linux":
        return ToolchainHints(
            title="Toolchain (Linux)",
            body=(
                "Cpyte typically needs clang (or a compatible compiler setup), plus GMP/MPFR dev packages.\n\n"
                "On Fedora/Bazzite, installing `clang`, `gmp-devel`, `mpfr-devel` (or equivalent) is often required. "
                "On Debian/Ubuntu: `clang`, `libgmp-dev`, `libmpfr-dev`."
            ),
            commands=[
                "# Debian/Ubuntu: sudo apt install clang libgmp-dev libmpfr-dev",
                "# Fedora: sudo dnf install clang gmp-devel mpfr-devel",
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
