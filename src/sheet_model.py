"""
Bridge between openpyxl Workbook objects and the merge engine's dict view.

Loads Sheet1 of an .xlsx and indexes it as:
  header_to_col: FieldName -> 1-based column index
  alias_to_row:  Alias     -> 1-based row index
  values:        (Alias, Field) -> normalized str

Constraints:
  - Only Sheet1 is processed (other sheets are passthrough at write time).
  - read_only=True is forbidden because it loses styles needed for write-back.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from openpyxl.workbook import Workbook

from src.merge_engine import normalize

SHEET_NAME = "Sheet1"


@dataclass
class SheetModel:
    workbook: Workbook
    sheet_name: str
    source_path: str
    header_to_col: dict[str, int] = field(default_factory=dict)
    alias_to_row: dict[str, int] = field(default_factory=dict)
    values: dict[tuple[str, str], str] = field(default_factory=dict)
    duplicate_aliases: list[str] = field(default_factory=list)
    blank_alias_rows: list[int] = field(default_factory=list)

    @property
    def alias_field(self) -> str:
        return "Alias"


def load_sheet_model(path: str | Path) -> SheetModel:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Excel 파일이 존재하지 않습니다: {p}")

    wb = openpyxl.load_workbook(filename=str(p), data_only=False, keep_links=True)
    if SHEET_NAME not in wb.sheetnames:
        raise ValueError(f"'{SHEET_NAME}' 시트를 찾을 수 없습니다: {p}")

    ws = wb[SHEET_NAME]
    model = SheetModel(workbook=wb, sheet_name=SHEET_NAME, source_path=str(p))

    for cell in ws[1]:
        header = normalize(cell.value)
        if not header:
            continue
        if header in model.header_to_col:
            continue
        model.header_to_col[header] = cell.column

    if "Alias" not in model.header_to_col:
        raise ValueError(f"'Alias' 컬럼을 1행에서 찾을 수 없습니다: {p}")

    alias_col = model.header_to_col["Alias"]
    seen_aliases: set[str] = set()

    for row_idx in range(2, ws.max_row + 1):
        alias_val = normalize(ws.cell(row=row_idx, column=alias_col).value)
        if not alias_val:
            model.blank_alias_rows.append(row_idx)
            continue
        if alias_val in seen_aliases:
            model.duplicate_aliases.append(alias_val)
            continue
        seen_aliases.add(alias_val)
        model.alias_to_row[alias_val] = row_idx

        for header, col_idx in model.header_to_col.items():
            v = normalize(ws.cell(row=row_idx, column=col_idx).value)
            model.values[(alias_val, header)] = v

    return model
