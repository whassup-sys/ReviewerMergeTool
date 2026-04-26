"""
The only module that touches openpyxl Workbook write-back and file I/O.

Strategy:
  - Mutate the master workbook in place, then save_as <merged>. Preserves
    frozen panes, autofilter, column widths, conditional formatting, drawings,
    defined names, and the other 3 sheets that aren't merged.
  - For new rows, copy styles from row 2 (first data row) cell-by-cell.
  - Distribute = shutil.copyfile + .bak.{timestamp}. No patching.
"""

from __future__ import annotations

import shutil
from copy import copy
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

from src.merge_engine import MergeResult
from src.sheet_model import SHEET_NAME, load_sheet_model

STYLE_ATTRS = ("font", "fill", "border", "alignment", "number_format", "protection")


def copy_row_style(ws: Worksheet, src_row: int, dst_row: int, max_col: int) -> None:
    """Copy per-cell style from src_row to dst_row across columns 1..max_col."""
    for c in range(1, max_col + 1):
        src = ws.cell(row=src_row, column=c)
        dst = ws.cell(row=dst_row, column=c)
        for attr in STYLE_ATTRS:
            try:
                setattr(dst, attr, copy(getattr(src, attr)))
            except (AttributeError, TypeError):
                pass
    src_dim = ws.row_dimensions.get(src_row)
    if src_dim is not None and src_dim.height is not None:
        ws.row_dimensions[dst_row].height = src_dim.height


def apply_changes_to_workbook(
    master_path: str | Path,
    merge_result: MergeResult,
    output_path: str | Path,
) -> None:
    """
    Re-load master fresh, apply auto + resolved + new rows, save to output_path.

    We re-load (not reuse the GUI's loaded model) so that mid-flight UI mutations
    can never accidentally corrupt the saved file. Re-load is ~1s for the 1.4MB
    real-world file.
    """
    master_path = Path(master_path)
    output_path = Path(output_path)

    wb = openpyxl.load_workbook(filename=str(master_path), data_only=False, keep_links=True)
    if SHEET_NAME not in wb.sheetnames:
        raise ValueError(f"'{SHEET_NAME}' 시트가 마스터에 없습니다: {master_path}")
    ws = wb[SHEET_NAME]

    header_to_col: dict[str, int] = {}
    for cell in ws[1]:
        if cell.value is None:
            continue
        h = str(cell.value).strip()
        if h and h not in header_to_col:
            header_to_col[h] = cell.column
    if "Alias" not in header_to_col:
        raise ValueError(f"마스터에 'Alias' 컬럼이 없습니다: {master_path}")
    alias_col = header_to_col["Alias"]

    alias_to_row: dict[str, int] = {}
    for row_idx in range(2, ws.max_row + 1):
        v = ws.cell(row=row_idx, column=alias_col).value
        if v is None:
            continue
        alias = str(v).strip()
        if alias and alias not in alias_to_row:
            alias_to_row[alias] = row_idx

    max_col = max(header_to_col.values()) if header_to_col else ws.max_column

    for ch in merge_result.auto_apply:
        r = alias_to_row.get(ch.alias)
        c = header_to_col.get(ch.field)
        if r is None or c is None:
            continue
        ws.cell(row=r, column=c).value = ch.new_value

    for cf in merge_result.conflicts:
        if cf.resolved_value is None:
            continue
        if cf.alias not in alias_to_row:
            continue
        r = alias_to_row[cf.alias]
        c = header_to_col.get(cf.field)
        if c is None:
            continue
        ws.cell(row=r, column=c).value = cf.resolved_value

    style_src_row = 2 if ws.max_row >= 2 else 1
    for nr in merge_result.new_rows:
        if nr.alias in alias_to_row:
            continue
        new_row_idx = ws.max_row + 1
        copy_row_style(ws, src_row=style_src_row, dst_row=new_row_idx, max_col=max_col)

        merged_fields: dict[str, str] = {"Alias": nr.alias}
        for src_dict in nr.sources.values():
            for fld, v in src_dict.items():
                if fld in merged_fields and merged_fields[fld] != "":
                    continue
                merged_fields[fld] = v

        for cf in merge_result.conflicts:
            if cf.alias == nr.alias and cf.resolved_value is not None:
                merged_fields[cf.field] = cf.resolved_value

        for fld, v in merged_fields.items():
            c = header_to_col.get(fld)
            if c is None:
                continue
            ws.cell(row=new_row_idx, column=c).value = v

        alias_to_row[nr.alias] = new_row_idx

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))


def distribute(
    merged_path: str | Path,
    master_path: str | Path,
    worker_paths: list[str | Path],
) -> list[str]:
    """
    Backup + overwrite master and each worker file with merged content.
    Returns a list of human-readable log lines.
    """
    log: list[str] = []
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    targets = [Path(master_path)] + [Path(p) for p in worker_paths]
    merged_path = Path(merged_path)

    for target in targets:
        try:
            bak = target.with_name(target.name + f".bak.{ts}")
            shutil.copyfile(str(target), str(bak))
            log.append(f"[OK] backup: {bak.name}")
        except FileNotFoundError:
            log.append(f"[SKIP] no source to back up: {target.name}")
        except PermissionError as e:
            log.append(f"[ERROR] backup 실패 (Excel에서 파일이 열려있는지 확인): {target.name} ({e})")
            continue
        except OSError as e:
            log.append(f"[ERROR] backup 실패: {target.name} ({e})")
            continue

        try:
            shutil.copyfile(str(merged_path), str(target))
            log.append(f"[OK] overwrite: {target}")
        except PermissionError as e:
            log.append(f"[ERROR] overwrite 실패 (Excel에서 파일이 열려있는지 확인): {target.name} ({e})")
        except OSError as e:
            log.append(f"[ERROR] overwrite 실패: {target.name} ({e})")

    return log


def smoke_load_summary(path: str | Path) -> str:
    """Manual smoke test helper used during development."""
    m = load_sheet_model(path)
    return (
        f"path={m.source_path}\n"
        f"sheet={m.sheet_name}\n"
        f"headers={len(m.header_to_col)} (sample: {list(m.header_to_col)[:5]})\n"
        f"aliases={len(m.alias_to_row)} (sample: {list(m.alias_to_row)[:3]})\n"
        f"values={len(m.values)} cells\n"
        f"duplicates={len(m.duplicate_aliases)}\n"
        f"blank_alias_rows={len(m.blank_alias_rows)}\n"
    )
