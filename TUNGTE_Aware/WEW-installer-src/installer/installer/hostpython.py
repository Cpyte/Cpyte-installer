from __future__ import annotations

import functools
import os
import shutil
import subprocess
import sys


@functools.lru_cache(maxsize=1)
def host_python() -> str:
    """Interpreter for pip/cpm subprocesses from a frozen app."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    candidates: list[str] = []
    env = os.environ.get("CPYTE_INSTALLER_PYTHON")
    if env:
        candidates.append(env)
    candidates.extend(["python3", "python", "py"])
    for name in candidates:
        path = shutil.which(name)
        if not path:
            continue
        try:
            proc = subprocess.run(
                [path, "-c", "import sys; assert sys.version_info >= (3, 11)"],
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
        except Exception:
            continue
        if proc.returncode == 0:
            return path
    return sys.executable
