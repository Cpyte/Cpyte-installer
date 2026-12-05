from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


APP_DIR_NAME = "cpyte-installer"
STATE_FILE_NAME = "state.json"


def app_state_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / APP_DIR_NAME
    return Path.home() / ".local" / "state" / APP_DIR_NAME


@dataclass
class PersistedState:
    scope: str = "user"  # "user" | "system"
    project_dir: str = ""
    last_selected_items: list[str] | None = None


def load_state() -> PersistedState:
    p = app_state_dir() / STATE_FILE_NAME
    if not p.exists():
        return PersistedState()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return PersistedState(
            scope=str(data.get("scope", "user")),
            project_dir=str(data.get("project_dir", "")),
            last_selected_items=data.get("last_selected_items"),
        )
    except Exception:
        return PersistedState()


def save_state(state: PersistedState) -> None:
    d = app_state_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / STATE_FILE_NAME
    p.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")
