"""
Discover team folders and worker files under data_table_root.

Layout assumed:
  <root>/NpcData.xlsx                    # global master
  <root>/NpcData_<TEAM>/*.xlsx           # team's worker files

Worker name = file basename without .xlsx.

Excluded patterns (not loaded as workers):
  - *.merged.xlsx
  - *.bak.* / *.bak.*.xlsx
  - ~$*.xlsx (Excel lock file)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MASTER_FILENAME = "NpcData.xlsx"
TEAM_FOLDER_PREFIX = "NpcData_"
MERGED_SUFFIX = ".merged.xlsx"
BACKUP_INFIX = ".bak."
EXCEL_LOCK_PREFIX = "~$"


@dataclass
class WorkerFile:
    name: str
    path: Path


@dataclass
class TeamSelection:
    team_folder: str
    team_path: Path
    master_path: Path
    workers: list[WorkerFile]


def list_teams(root: str | Path) -> list[str]:
    """Return sorted list of team folder names (NpcData_*) directly under root."""
    root_path = Path(root)
    if not root_path.is_dir():
        return []
    teams: list[str] = []
    for entry in root_path.iterdir():
        if entry.is_dir() and entry.name.startswith(TEAM_FOLDER_PREFIX) and entry.name != "NpcData":
            teams.append(entry.name)
    teams.sort()
    return teams


def is_worker_candidate(p: Path) -> bool:
    name = p.name
    if not name.lower().endswith(".xlsx"):
        return False
    if name.startswith(EXCEL_LOCK_PREFIX):
        return False
    if name.lower().endswith(MERGED_SUFFIX.lower()):
        return False
    if BACKUP_INFIX in name:
        return False
    return True


def discover_workers(team_path: str | Path) -> list[WorkerFile]:
    """Scan a team folder for worker xlsx files (excluding merged/backups/locks)."""
    p = Path(team_path)
    if not p.is_dir():
        return []
    out: list[WorkerFile] = []
    for f in sorted(p.iterdir()):
        if not f.is_file():
            continue
        if not is_worker_candidate(f):
            continue
        out.append(WorkerFile(name=f.stem, path=f))
    return out


def resolve_team(root: str | Path, team_folder: str) -> TeamSelection:
    """
    Build a fully-resolved TeamSelection for the given team folder name.
    Raises FileNotFoundError if root, master, or team folder is missing.
    """
    root_path = Path(root)
    if not root_path.is_dir():
        raise FileNotFoundError(f"DataTableExcel 루트 폴더를 찾을 수 없습니다: {root_path}")

    master_path = root_path / MASTER_FILENAME
    if not master_path.is_file():
        raise FileNotFoundError(f"마스터 파일을 찾을 수 없습니다: {master_path}")

    team_path = root_path / team_folder
    if not team_path.is_dir():
        raise FileNotFoundError(f"팀 폴더를 찾을 수 없습니다: {team_path}")

    workers = discover_workers(team_path)
    return TeamSelection(
        team_folder=team_folder,
        team_path=team_path,
        master_path=master_path,
        workers=workers,
    )
