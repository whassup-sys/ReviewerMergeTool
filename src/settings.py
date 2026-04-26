"""
settings.json read/write next to the executable (or main.py in dev).

Schema:
  {
    "data_table_root": "E:\\\\LLL\\\\ws\\\\...\\\\DataTableExcel",
    "last_team": "NpcData_PVE"
  }
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

SETTINGS_FILENAME = "settings.json"


@dataclass
class Settings:
    data_table_root: str = ""
    last_team: str = ""
    enforce_whitelist: bool = False
    allowed_team_paths: list[str] = field(default_factory=list)


def settings_path() -> Path:
    base = Path(sys.argv[0]).resolve().parent if sys.argv and sys.argv[0] else Path.cwd()
    return base / SETTINGS_FILENAME


def load_settings() -> Settings:
    p = settings_path()
    if not p.is_file():
        return Settings()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return Settings()
        raw_allowed = data.get("allowed_team_paths", [])
        allowed = [str(x) for x in raw_allowed] if isinstance(raw_allowed, list) else []
        return Settings(
            data_table_root=str(data.get("data_table_root", "")),
            last_team=str(data.get("last_team", "")),
            enforce_whitelist=bool(data.get("enforce_whitelist", False)),
            allowed_team_paths=allowed,
        )
    except (json.JSONDecodeError, OSError):
        return Settings()


def save_settings(s: Settings) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(s), ensure_ascii=False, indent=2)

    fd, tmp_name = tempfile.mkstemp(prefix=".settings_", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_name, str(p))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
