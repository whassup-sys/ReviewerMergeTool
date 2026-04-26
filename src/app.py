"""
Top-level Tk app: Notebook with 3 tabs and shared AppState.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import messagebox, ttk

from src.gui.conflict_view import ConflictView
from src.gui.distribute_view import DistributeView
from src.gui.file_picker_view import FilePickerView
from src.merge_engine import MergeResult
from src.settings import Settings, load_settings, save_settings
from src.sheet_model import SheetModel
from src.team_discovery import MASTER_FILENAME, TeamSelection


@dataclass
class AppState:
    settings: Settings = field(default_factory=Settings)
    team_selection: TeamSelection | None = None
    master_model: SheetModel | None = None
    worker_models: dict[str, SheetModel] = field(default_factory=dict)
    merge_result: MergeResult | None = None
    merged_path: str | None = None


class ReviewerMergeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Reviewer Merge Tool")
        self.root.geometry("1100x720")

        self.state = AppState(settings=load_settings())

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)

        self.file_picker = FilePickerView(self.notebook, self.state, self._on_analysis_done)
        self.conflict = ConflictView(self.notebook, self.state, self._on_ready_to_distribute)
        self.distribute = DistributeView(self.notebook, self.state)

        self.notebook.add(self.file_picker, text="1. 파일 선택")
        self.notebook.add(self.conflict, text="2. 충돌 해결")
        self.notebook.add(self.distribute, text="3. 머지 및 배포")

        self.notebook.tab(1, state="disabled")
        self.notebook.tab(2, state="disabled")

    def _on_analysis_done(self):
        self.notebook.tab(1, state="normal")
        self.conflict.refresh_from_state()
        self.notebook.select(1)

    def _on_ready_to_distribute(self):
        self.notebook.tab(2, state="normal")
        self.distribute.refresh_from_state()
        self.notebook.select(2)


def _validate_bootstrap_arg(
    arg: str, allowed_paths: list[str], enforce_whitelist: bool
) -> tuple[Path, str] | None:
    p = Path(arg).resolve()
    if not p.is_dir():
        messagebox.showerror("팀 폴더를 찾을 수 없습니다", str(p))
        return None

    if enforce_whitelist:
        target = os.path.normcase(str(p))
        allowed_norm = []
        for x in allowed_paths:
            try:
                allowed_norm.append(os.path.normcase(str(Path(x).resolve())))
            except OSError:
                continue
        if target not in allowed_norm:
            messagebox.showerror(
                "허용 폴더 목록에 없음",
                f"{p}\n\nsettings.json의 allowed_team_paths에 추가한 후 다시 시도하세요.",
            )
            return None

    if not p.name.startswith("NpcData_") or p.name == "NpcData":
        messagebox.showerror(
            "팀 폴더 이름 규칙 오류",
            f"{p.name}\n\n팀 폴더는 NpcData_<TEAM> 형태여야 합니다.",
        )
        return None

    master = p.parent / MASTER_FILENAME
    if not master.is_file():
        messagebox.showerror("마스터 파일이 없습니다", str(master))
        return None

    return (p.parent, p.name)


def main():
    args = sys.argv[1:]
    bootstrap: tuple[Path, str] | None = None

    if args:
        warmup = tk.Tk()
        warmup.withdraw()
        pre = load_settings()
        bootstrap = _validate_bootstrap_arg(args[0], pre.allowed_team_paths, pre.enforce_whitelist)
        warmup.destroy()
        if bootstrap is None:
            return
        pre.data_table_root = str(bootstrap[0])
        pre.last_team = bootstrap[1]
        try:
            save_settings(pre)
        except OSError:
            pass

    root = tk.Tk()
    try:
        style = ttk.Style(root)
        style.theme_use("clam")
    except tk.TclError:
        pass
    app = ReviewerMergeApp(root)

    if bootstrap is not None:
        boot_root, boot_team = bootstrap
        root.after(0, lambda: app.file_picker.run_analysis(str(boot_root), boot_team))

    root.mainloop()
