from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InstallItem:
    id: str
    label: str
    description: str
    kind: str  # "pip" | "cpm_package"
    pip_spec: str | None = None
    cpm_spec: str | None = None
    default_selected: bool = True
    requires_network: bool = True
    notes: str = ""
    required: bool = False


def default_catalog() -> list[InstallItem]:
    """Selectable ecosystem components (installed from network registries).

    Policy (per project direction): everything except **cpyte** and a working
    **C toolchain (clang + C standard library/ISO C environment)** is optional.
    - **cpyte** is required (installed here via pip).
    - **clang + C ISO/C stdlib**: required to compile, installed from the
      Toolchain tab (auto-install via package manager, Homebrew, or the
      official LLVM binary).
    - **cpyte-cpm** and **CPM packages** are optional.
    """
    return [
        InstallItem(
            id="cpyte",
            label="Cpyte compiler (cpyte) — required",
            description="Core compiler package (PyPI). Provides the `cpy` CLI after install/PATH setup.",
            kind="pip",
            pip_spec="cpyte",
            default_selected=True,
            required=True,
        ),
        InstallItem(
            id="cpyte_cpm",
            label="CPM package manager (cpyte-cpm) — optional",
            description="Package manager CLI `cpm` (PyPI). Installs Cpyte packages from the Cpyte registry.",
            kind="pip",
            pip_spec="cpyte-cpm",
            default_selected=False,
        ),
        InstallItem(
            id="cpm_std_math",
            label="CPM package: @std/math — optional",
            description="Fetch/install `@std/math` into a CPM project via `cpm add`.",
            kind="cpm_package",
            cpm_spec="@std/math",
            default_selected=False,
            notes="Runs `cpm add @std/math` in the selected project directory (must be a CPM project / run `cpm init` first if needed).",
        ),
        InstallItem(
            id="cpm_std_random",
            label="CPM package: @std/random — optional",
            description="Fetch/install `@std/random` into a CPM project via `cpm add`.",
            kind="cpm_package",
            cpm_spec="@std/random",
            default_selected=False,
            notes="Runs `cpm add @std/random` in the selected project directory.",
        ),
        InstallItem(
            id="cpm_std_collections",
            label="CPM package: @std/collections — optional",
            description="Fetch/install `@std/collections` into a CPM project via `cpm add`.",
            kind="cpm_package",
            cpm_spec="@std/collections",
            default_selected=False,
            notes="Runs `cpm add @std/collections` in the selected project directory.",
        ),
    ]
