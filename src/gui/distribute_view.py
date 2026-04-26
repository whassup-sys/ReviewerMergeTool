"""
Tab 3 — Merge file generation + distribute.

Two-step gating:
  1) "머지 파일 생성" → writes <root>/NpcData.merged.xlsx (mutate-in-place of master).
  2) "배포" → backup + overwrite master and selected team's worker files.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from src.excel_io import apply_changes_to_workbook, distribute

MERGED_FILENAME = "NpcData.merged.xlsx"


class DistributeView(ttk.Frame):
    def __init__(self, parent, state):
        super().__init__(parent)
        self.state = state
        self._build_ui()

    def _build_ui(self):
        info = ttk.LabelFrame(self, text="대상")
        info.pack(fill="x", padx=8, pady=8)
        self.info_var = tk.StringVar(value="(분석 결과 없음)")
        ttk.Label(info, textvariable=self.info_var, anchor="w", justify="left").pack(
            fill="x", padx=8, pady=8
        )

        action = ttk.Frame(self)
        action.pack(fill="x", padx=8, pady=4)

        self.merge_btn = ttk.Button(
            action, text="1단계: 머지 파일 생성 (NpcData.merged.xlsx)", command=self._on_merge
        )
        self.merge_btn.pack(side="left", padx=(0, 8))

        self.distribute_btn = ttk.Button(
            action,
            text="2단계: 배포 (마스터 + 워커 덮어쓰기)",
            command=self._on_distribute,
            state="disabled",
        )
        self.distribute_btn.pack(side="left")

        log_frame = ttk.LabelFrame(self, text="로그")
        log_frame.pack(fill="both", expand=True, padx=8, pady=8)
        self.log = tk.Text(log_frame, height=18, wrap="none")
        self.log.pack(fill="both", expand=True, padx=8, pady=8)
        self.log.configure(state="disabled")

    def refresh_from_state(self):
        self._reset()
        sel = self.state.team_selection
        if sel is None:
            self.info_var.set("(분석 결과 없음)")
            return
        merged_path = sel.master_path.parent / MERGED_FILENAME
        worker_lines = "\n".join(f"  - {w.name}: {w.path}" for w in sel.workers)
        self.info_var.set(
            f"팀: {sel.team_folder}\n"
            f"마스터: {sel.master_path}\n"
            f"머지 결과 파일이 생성될 위치: {merged_path}\n"
            f"작업자 파일 ({len(sel.workers)}개):\n{worker_lines}"
        )

    def _reset(self):
        self.state.merged_path = None
        self.distribute_btn.configure(state="disabled")
        self.merge_btn.configure(state="normal")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _append_log(self, line: str):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.update_idletasks()

    def _on_merge(self):
        sel = self.state.team_selection
        result = self.state.merge_result
        if sel is None or result is None:
            messagebox.showerror("상태 오류", "분석 결과가 없습니다. 1번 탭부터 다시 진행하세요.")
            return
        if not result.all_conflicts_resolved():
            messagebox.showerror(
                "충돌 미해결", "충돌이 모두 해결되지 않았습니다. 2번 탭에서 해결해주세요."
            )
            return

        merged_path = sel.master_path.parent / MERGED_FILENAME
        self.merge_btn.configure(state="disabled")
        self._append_log(f"[머지] {sel.master_path} -> {merged_path}")
        try:
            apply_changes_to_workbook(sel.master_path, result, merged_path)
        except (FileNotFoundError, ValueError, PermissionError, OSError) as e:
            messagebox.showerror("머지 실패", str(e))
            self._append_log(f"[ERROR] 머지 실패: {e}")
            self.merge_btn.configure(state="normal")
            return

        self.state.merged_path = str(merged_path)
        self._append_log(f"[OK] 머지 파일 생성: {merged_path}")
        self._append_log(
            f"  자동 적용 {len(result.auto_apply)}건 / "
            f"해결된 충돌 {sum(1 for c in result.conflicts if c.is_resolved())}건 / "
            f"신규 행 {len(result.new_rows)}건 반영"
        )
        self.distribute_btn.configure(state="normal")

    def _on_distribute(self):
        sel = self.state.team_selection
        merged = self.state.merged_path
        if sel is None or merged is None:
            messagebox.showerror("상태 오류", "먼저 1단계 머지 파일 생성을 완료하세요.")
            return

        if not Path(merged).is_file():
            messagebox.showerror("머지 파일 없음", f"머지 파일이 사라졌습니다: {merged}")
            return

        if not messagebox.askyesno(
            "배포 확인",
            "마스터와 선택된 팀 폴더의 모든 작업자 파일을 머지 결과로 덮어씁니다.\n"
            f"각 파일은 .bak.<timestamp>으로 백업됩니다.\n\n"
            f"팀: {sel.team_folder}\n"
            f"대상 파일 수: {1 + len(sel.workers)}개\n\n"
            "계속 진행하시겠습니까?",
        ):
            return

        self.distribute_btn.configure(state="disabled")
        self._append_log(f"[배포 시작] team={sel.team_folder}")

        worker_paths = [w.path for w in sel.workers]
        log_lines = distribute(merged, sel.master_path, worker_paths)
        for line in log_lines:
            self._append_log(line)
        self._append_log("[배포 완료]")

        messagebox.showinfo(
            "배포 완료", f"팀 '{sel.team_folder}' 배포가 완료되었습니다.\n로그를 확인하세요."
        )
