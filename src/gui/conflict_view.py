"""
Tab 2 — Conflict resolution.

Layout:
  - Top: auto-applied summary + new-rows summary
  - Middle: Treeview of conflicts with status column (resolved / 미해결)
  - Bottom: Choice panel for selected conflict (radio + 직접 입력)
  - Footer: "머지 및 전체 배포" button (enabled only when all conflicts resolved)
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from src.merge_engine import ConflictCell, MergeResult


class ConflictView(ttk.Frame):
    def __init__(self, parent, state, on_done: Callable[[], None]):
        super().__init__(parent)
        self.state = state
        self.on_done = on_done

        self._iid_to_conflict: dict[str, ConflictCell] = {}
        self._current_choice_var: tk.StringVar | None = None
        self._custom_var = tk.StringVar()
        self._selected_iid: str | None = None

        self._build_ui()

    def _build_ui(self):
        summary_frame = ttk.LabelFrame(self, text="요약")
        summary_frame.pack(fill="x", padx=8, pady=8)
        self.summary_var = tk.StringVar(value="(분석 결과 없음)")
        ttk.Label(summary_frame, textvariable=self.summary_var, anchor="w").pack(
            fill="x", padx=8, pady=8
        )

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=4)

        left = ttk.LabelFrame(body, text="충돌 (Case C)")
        body.add(left, weight=2)

        self.tree = ttk.Treeview(
            left,
            columns=("alias", "field", "master", "status"),
            show="headings",
            selectmode="browse",
        )
        self.tree.heading("alias", text="Alias")
        self.tree.heading("field", text="Field")
        self.tree.heading("master", text="마스터 값")
        self.tree.heading("status", text="해결 상태")
        self.tree.column("alias", width=180)
        self.tree.column("field", width=180)
        self.tree.column("master", width=120)
        self.tree.column("status", width=160)

        ysb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        ysb.pack(side="right", fill="y", pady=8)

        self.tree.bind("<<TreeviewSelect>>", self._on_select_conflict)
        self.tree.tag_configure("unresolved", foreground="#b00020")
        self.tree.tag_configure("resolved", foreground="#1b5e20")

        right = ttk.LabelFrame(body, text="선택 항목 — 값 결정")
        body.add(right, weight=3)

        self.detail_header_var = tk.StringVar(value="(목록에서 항목을 선택하세요)")
        ttk.Label(right, textvariable=self.detail_header_var, anchor="w", font=("", 10, "bold")).pack(
            fill="x", padx=8, pady=(8, 4)
        )

        self.choice_container = ttk.Frame(right)
        self.choice_container.pack(fill="both", expand=True, padx=8, pady=4)

        custom_row = ttk.Frame(right)
        custom_row.pack(fill="x", padx=8, pady=(4, 8))
        ttk.Label(custom_row, text="직접 입력:").pack(side="left")
        self.custom_entry = ttk.Entry(custom_row, textvariable=self._custom_var)
        self.custom_entry.pack(side="left", fill="x", expand=True, padx=(8, 8))
        self.custom_entry.bind("<KeyRelease>", lambda _e: self._on_custom_changed())

        ttk.Button(right, text="이 항목 적용", command=self._apply_current).pack(
            anchor="e", padx=8, pady=(0, 8)
        )

        new_rows_frame = ttk.LabelFrame(self, text="신규 행 (Case D, 자동 추가)")
        new_rows_frame.pack(fill="x", padx=8, pady=4)
        self.new_rows_text = tk.Text(new_rows_frame, height=5, wrap="none")
        self.new_rows_text.pack(fill="x", padx=8, pady=8)
        self.new_rows_text.configure(state="disabled")

        footer = ttk.Frame(self)
        footer.pack(fill="x", padx=8, pady=8)
        self.footer_status_var = tk.StringVar(value="")
        ttk.Label(footer, textvariable=self.footer_status_var, foreground="#444").pack(side="left")
        self.go_btn = ttk.Button(
            footer, text="머지 및 전체 배포로 이동 →", command=self._on_go, state="disabled"
        )
        self.go_btn.pack(side="right")

    def refresh_from_state(self):
        result: MergeResult | None = self.state.merge_result
        self.tree.delete(*self.tree.get_children())
        self._iid_to_conflict.clear()
        self._selected_iid = None
        self._clear_choice_panel()

        if result is None:
            self.summary_var.set("(분석 결과 없음)")
            self._set_new_rows([])
            self._update_footer()
            return

        self.summary_var.set(
            f"자동 적용: {len(result.auto_apply)}건  |  "
            f"충돌: {len(result.conflicts)}건  |  "
            f"신규 행: {len(result.new_rows)}건"
        )

        for idx, c in enumerate(result.conflicts):
            iid = f"c{idx}"
            tag = "resolved" if c.is_resolved() else "unresolved"
            status = c.resolved_value if c.is_resolved() else "미해결"
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(c.alias, c.field, c.master_value, status),
                tags=(tag,),
            )
            self._iid_to_conflict[iid] = c

        self._set_new_rows(
            [f"{nr.alias}  ({', '.join(nr.sources.keys())})" for nr in result.new_rows]
        )
        self._update_footer()

    def _set_new_rows(self, lines):
        self.new_rows_text.configure(state="normal")
        self.new_rows_text.delete("1.0", "end")
        if lines:
            self.new_rows_text.insert("1.0", "\n".join(lines))
        else:
            self.new_rows_text.insert("1.0", "(없음)")
        self.new_rows_text.configure(state="disabled")

    def _on_select_conflict(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        self._selected_iid = iid
        cf = self._iid_to_conflict.get(iid)
        if cf is None:
            return
        self._render_choice_panel(cf)

    def _clear_choice_panel(self):
        for child in self.choice_container.winfo_children():
            child.destroy()
        self.detail_header_var.set("(목록에서 항목을 선택하세요)")
        self._current_choice_var = None
        self._custom_var.set("")

    def _render_choice_panel(self, cf: ConflictCell):
        for child in self.choice_container.winfo_children():
            child.destroy()

        self.detail_header_var.set(f"Alias: {cf.alias}    Field: {cf.field}")

        var = tk.StringVar()
        self._current_choice_var = var

        master_label = "마스터 원본"
        master_value = cf.master_value if cf.master_value != "" else "(빈 값)"
        ttk.Radiobutton(
            self.choice_container,
            text=f"{master_label}: {master_value!r}",
            variable=var,
            value=f"__master__::{cf.master_value}",
        ).pack(anchor="w", pady=2)

        for worker, value in cf.proposals:
            display_value = value if value != "" else "(빈 값)"
            ttk.Radiobutton(
                self.choice_container,
                text=f"{worker}: {display_value!r}",
                variable=var,
                value=f"__worker__::{value}",
            ).pack(anchor="w", pady=2)

        ttk.Radiobutton(
            self.choice_container,
            text="직접 입력 (아래 입력란 사용)",
            variable=var,
            value="__custom__",
        ).pack(anchor="w", pady=2)

        if cf.is_resolved():
            preset_value = cf.resolved_value or ""
            matched = False
            if preset_value == cf.master_value:
                var.set(f"__master__::{cf.master_value}")
                matched = True
            else:
                for worker, value in cf.proposals:
                    if value == preset_value:
                        var.set(f"__worker__::{value}")
                        matched = True
                        break
            if not matched:
                var.set("__custom__")
                self._custom_var.set(preset_value)
            else:
                self._custom_var.set("")

    def _on_custom_changed(self):
        if self._current_choice_var is None:
            return
        if self._custom_var.get():
            self._current_choice_var.set("__custom__")

    def _apply_current(self):
        if self._selected_iid is None or self._current_choice_var is None:
            return
        cf = self._iid_to_conflict.get(self._selected_iid)
        if cf is None:
            return

        choice = self._current_choice_var.get()
        if not choice:
            self.footer_status_var.set("값을 선택하거나 직접 입력해주세요.")
            return

        if choice == "__custom__":
            cf.resolved_value = self._custom_var.get().strip()
        elif choice.startswith("__master__::"):
            cf.resolved_value = choice[len("__master__::"):]
        elif choice.startswith("__worker__::"):
            cf.resolved_value = choice[len("__worker__::"):]
        else:
            cf.resolved_value = choice

        status = cf.resolved_value if cf.resolved_value != "" else "(빈 값)"
        self.tree.item(
            self._selected_iid,
            values=(cf.alias, cf.field, cf.master_value, status),
            tags=("resolved",),
        )
        self.footer_status_var.set(f"적용됨: {cf.alias} / {cf.field} = {status!r}")
        self._update_footer()

    def _update_footer(self):
        result = self.state.merge_result
        if result is None:
            self.go_btn.configure(state="disabled")
            return
        unresolved = [c for c in result.conflicts if not c.is_resolved()]
        if not unresolved:
            self.go_btn.configure(state="normal")
            if result.conflicts:
                self.footer_status_var.set("모든 충돌 해결 완료. 다음 단계로 이동하세요.")
            else:
                self.footer_status_var.set("충돌 없음. 다음 단계로 이동하세요.")
        else:
            self.go_btn.configure(state="disabled")
            self.footer_status_var.set(f"미해결 충돌 {len(unresolved)}건 남음")

    def _on_go(self):
        self.on_done()
