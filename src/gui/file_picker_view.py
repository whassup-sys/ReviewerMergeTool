"""
Tab 1 — Team & file picker.

Flow:
  - Show data_table_root (Browse... to change). Persist to settings.json.
  - Auto-discover NpcData_* team folders, populate combobox.
  - On team change: re-scan workers, show preview list (filenames).
  - "분석" button: load master + each worker via load_sheet_model, run
    compute_diff + classify_changes, stash MergeResult on AppState, switch to Tab 2.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from src.merge_engine import classify_changes, compute_diff
from src.settings import save_settings
from src.sheet_model import load_sheet_model
from src.team_discovery import (
    MASTER_FILENAME,
    discover_workers,
    list_teams,
    resolve_team,
)


class FilePickerView(ttk.Frame):
    def __init__(self, parent, state, on_done: Callable[[], None]):
        super().__init__(parent)
        self.state = state
        self.on_done = on_done

        self._build_ui()
        self._seed_from_settings()

    def _build_ui(self):
        root_frame = ttk.LabelFrame(self, text="DataTableExcel 루트 폴더")
        root_frame.pack(fill="x", padx=8, pady=8)

        self.root_var = tk.StringVar()
        ttk.Entry(root_frame, textvariable=self.root_var, state="readonly").pack(
            side="left", fill="x", expand=True, padx=(8, 4), pady=8
        )
        ttk.Button(root_frame, text="Browse...", command=self._on_browse_root).pack(
            side="right", padx=8, pady=8
        )

        team_frame = ttk.LabelFrame(self, text="팀 선택")
        team_frame.pack(fill="x", padx=8, pady=4)

        self.team_var = tk.StringVar()
        self.team_combo = ttk.Combobox(
            team_frame, textvariable=self.team_var, state="readonly", values=[]
        )
        self.team_combo.pack(side="left", fill="x", expand=True, padx=(8, 4), pady=8)
        self.team_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_team_changed())
        ttk.Button(team_frame, text="새로고침", command=self._refresh_teams).pack(
            side="right", padx=8, pady=8
        )

        preview_frame = ttk.LabelFrame(self, text="대상 파일")
        preview_frame.pack(fill="both", expand=True, padx=8, pady=4)

        self.preview = tk.Text(preview_frame, height=14, wrap="none")
        self.preview.pack(fill="both", expand=True, padx=8, pady=8)
        self.preview.configure(state="disabled")

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=8, pady=8)

        self.status_var = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.status_var, foreground="#444").pack(side="left")

        self.analyze_btn = ttk.Button(bottom, text="분석", command=self._on_analyze)
        self.analyze_btn.pack(side="right")

    def _seed_from_settings(self):
        s = self.state.settings
        if s.data_table_root and Path(s.data_table_root).is_dir():
            self.root_var.set(s.data_table_root)
            self._refresh_teams()
            if s.last_team and s.last_team in self.team_combo["values"]:
                self.team_var.set(s.last_team)
                self._on_team_changed()

    def _on_browse_root(self):
        initial = self.root_var.get() or ""
        chosen = filedialog.askdirectory(
            title="DataTableExcel 루트 폴더 선택", initialdir=initial or None
        )
        if not chosen:
            return
        self.root_var.set(chosen)
        self.state.settings.data_table_root = chosen
        try:
            save_settings(self.state.settings)
        except OSError as e:
            messagebox.showwarning("설정 저장 실패", str(e))
        self._refresh_teams()

    def _refresh_teams(self):
        root = self.root_var.get()
        if not root:
            self.team_combo["values"] = []
            self.team_var.set("")
            self._update_preview([])
            return
        teams = list_teams(root)
        self.team_combo["values"] = teams
        if not teams:
            self.team_var.set("")
            self._update_preview([f"⚠ '{root}' 안에 'NpcData_*' 형태의 팀 폴더가 없습니다."])
            return
        if self.team_var.get() not in teams:
            self.team_var.set(teams[0])
        self._on_team_changed()

    def _on_team_changed(self):
        root = self.root_var.get()
        team = self.team_var.get()
        if not root or not team:
            return

        master_path = Path(root) / MASTER_FILENAME
        team_path = Path(root) / team
        workers = discover_workers(team_path)

        lines = [
            f"마스터: {master_path}",
            f"  존재 여부: {'OK' if master_path.is_file() else '없음 (마스터 파일이 누락되었습니다)'}",
            "",
            f"팀 폴더: {team_path}",
            f"작업자 파일 ({len(workers)}개):",
        ]
        if not workers:
            lines.append("  (작업자 파일이 없습니다 - 폴더에 .xlsx 파일을 추가하세요)")
        else:
            for w in workers:
                lines.append(f"  - {w.name}  ({w.path.name})")

        self._update_preview(lines)

        self.state.settings.last_team = team
        try:
            save_settings(self.state.settings)
        except OSError:
            pass

    def _update_preview(self, lines):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", "\n".join(lines))
        self.preview.configure(state="disabled")

    def _on_analyze(self):
        root = self.root_var.get()
        team = self.team_var.get()
        if not root or not team:
            messagebox.showerror("입력 필요", "루트 폴더와 팀을 선택해주세요.")
            return
        self.run_analysis(root, team)

    def run_analysis(self, root: str, team: str) -> bool:
        try:
            selection = resolve_team(root, team)
        except FileNotFoundError as e:
            messagebox.showerror("파일 없음", str(e))
            return False

        if not selection.workers:
            messagebox.showerror(
                "작업자 없음",
                f"'{team}' 폴더에 머지할 작업자 .xlsx 파일이 없습니다.",
            )
            return False

        self.analyze_btn.configure(state="disabled")
        self.status_var.set("분석 중...")
        self.update_idletasks()

        try:
            master = load_sheet_model(selection.master_path)
        except (FileNotFoundError, ValueError) as e:
            messagebox.showerror("마스터 로드 실패", str(e))
            self._reset_status()
            return False

        worker_models = {}
        for w in selection.workers:
            try:
                worker_models[w.name] = load_sheet_model(w.path)
            except (FileNotFoundError, ValueError) as e:
                messagebox.showerror("작업자 로드 실패", f"{w.name}: {e}")
                self._reset_status()
                return False

        warnings = []
        if master.duplicate_aliases:
            warnings.append(
                f"마스터에 중복 Alias {len(master.duplicate_aliases)}개 (first-wins 적용): "
                + ", ".join(master.duplicate_aliases[:5])
                + ("..." if len(master.duplicate_aliases) > 5 else "")
            )
        for name, m in worker_models.items():
            if m.duplicate_aliases:
                warnings.append(
                    f"작업자 '{name}'에 중복 Alias {len(m.duplicate_aliases)}개 (first-wins): "
                    + ", ".join(m.duplicate_aliases[:5])
                    + ("..." if len(m.duplicate_aliases) > 5 else "")
                )
        if warnings:
            messagebox.showwarning("중복 Alias 감지", "\n\n".join(warnings))

        per_worker_diffs = {}
        for name, wm in worker_models.items():
            per_worker_diffs[name] = compute_diff(
                master.alias_to_row.keys(),
                master.header_to_col.keys(),
                master.values,
                wm.alias_to_row.keys(),
                wm.values,
                name,
            )

        result = classify_changes(master.values, per_worker_diffs)

        self.state.team_selection = selection
        self.state.master_model = master
        self.state.worker_models = worker_models
        self.state.merge_result = result
        self.state.merged_path = None

        self.status_var.set(
            f"분석 완료: 자동 적용 {len(result.auto_apply)}건, "
            f"충돌 {len(result.conflicts)}건, 신규 행 {len(result.new_rows)}건"
        )
        self.analyze_btn.configure(state="normal")
        self.on_done()
        return True

    def _reset_status(self):
        self.status_var.set("")
        self.analyze_btn.configure(state="normal")
