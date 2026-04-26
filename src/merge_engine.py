"""
Pure-logic 3-way merge engine. No openpyxl imports allowed here.
Operates on plain dicts so it is unit-testable without Excel files.

Cases:
  A: 1 worker changed (Alias, Field) -> auto_apply
  B: N workers changed to same value  -> auto_apply
  C: N workers changed to diff values -> conflicts (UI resolves)
  D: Alias missing in master, present in worker(s) -> new_rows
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable


def normalize(v) -> str:
    """Normalize cell values for comparison: None/empty/whitespace all collapse to ''."""
    if v is None:
        return ""
    return str(v).strip()


@dataclass(frozen=True)
class CellChange:
    alias: str
    field: str
    old_value: str
    new_value: str
    worker: str


@dataclass
class ConflictCell:
    alias: str
    field: str
    master_value: str
    proposals: list[tuple[str, str]]
    resolved_value: str | None = None

    def is_resolved(self) -> bool:
        return self.resolved_value is not None


@dataclass
class NewRow:
    alias: str
    sources: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class MergeResult:
    auto_apply: list[CellChange] = field(default_factory=list)
    conflicts: list[ConflictCell] = field(default_factory=list)
    new_rows: list[NewRow] = field(default_factory=list)

    def all_conflicts_resolved(self) -> bool:
        return all(c.is_resolved() for c in self.conflicts)


WorkerDiff = tuple[list[CellChange], list[NewRow]]


def compute_diff(
    master_aliases: Iterable[str],
    master_fields: Iterable[str],
    master_values: dict[tuple[str, str], str],
    worker_aliases: Iterable[str],
    worker_values: dict[tuple[str, str], str],
    worker_name: str,
) -> WorkerDiff:
    """
    Compute (cell_changes, new_rows) between master and one worker.

    Iterates only over master.fields so:
      - Worker extra columns are silently ignored.
      - Worker missing columns produce no diff -> master value preserved.

    For aliases not in master, collect a NewRow with non-empty cells from worker
    (only across master's known fields).
    """
    master_alias_set = set(master_aliases)
    master_field_list = list(master_fields)

    cell_changes: list[CellChange] = []
    new_rows: list[NewRow] = []

    for alias in worker_aliases:
        if alias not in master_alias_set:
            row_data = {}
            for fld in master_field_list:
                v = worker_values.get((alias, fld), "")
                if v != "":
                    row_data[fld] = v
            new_rows.append(NewRow(alias=alias, sources={worker_name: row_data}))
            continue

        for fld in master_field_list:
            m_val = master_values.get((alias, fld), "")
            w_val = worker_values.get((alias, fld), "")
            if m_val != w_val:
                cell_changes.append(
                    CellChange(
                        alias=alias,
                        field=fld,
                        old_value=m_val,
                        new_value=w_val,
                        worker=worker_name,
                    )
                )

    return cell_changes, new_rows


def classify_changes(
    master_values: dict[tuple[str, str], str],
    per_worker_diffs: dict[str, WorkerDiff],
) -> MergeResult:
    """
    Bucket per-worker diffs into auto_apply / conflicts / new_rows.

    For Case D rows that appear in multiple workers with differing per-field values,
    emit per-field ConflictCell entries (master_value="") so the UI handles them
    uniformly with Case C.
    """
    by_cell: dict[tuple[str, str], list[CellChange]] = defaultdict(list)
    for changes, _ in per_worker_diffs.values():
        for ch in changes:
            by_cell[(ch.alias, ch.field)].append(ch)

    auto_apply: list[CellChange] = []
    conflicts: list[ConflictCell] = []

    for (alias, fld), changes in by_cell.items():
        distinct_values = {ch.new_value for ch in changes}
        if len(distinct_values) == 1:
            auto_apply.append(changes[0])
        else:
            seen: set[tuple[str, str]] = set()
            proposals: list[tuple[str, str]] = []
            for ch in changes:
                key = (ch.worker, ch.new_value)
                if key in seen:
                    continue
                seen.add(key)
                proposals.append(key)
            conflicts.append(
                ConflictCell(
                    alias=alias,
                    field=fld,
                    master_value=changes[0].old_value,
                    proposals=proposals,
                )
            )

    new_rows_by_alias: dict[str, NewRow] = {}
    for _, nrs in per_worker_diffs.values():
        for nr in nrs:
            existing = new_rows_by_alias.get(nr.alias)
            if existing is None:
                new_rows_by_alias[nr.alias] = NewRow(
                    alias=nr.alias, sources=dict(nr.sources)
                )
            else:
                existing.sources.update(nr.sources)

    for nr in new_rows_by_alias.values():
        if len(nr.sources) >= 2:
            all_fields: set[str] = set()
            for src in nr.sources.values():
                all_fields.update(src.keys())
            for fld in sorted(all_fields):
                pairs = [(w, src.get(fld, "")) for w, src in nr.sources.items()]
                distinct = {v for _, v in pairs}
                if len(distinct) > 1:
                    conflicts.append(
                        ConflictCell(
                            alias=nr.alias,
                            field=fld,
                            master_value="",
                            proposals=sorted(set(pairs)),
                        )
                    )

    return MergeResult(
        auto_apply=auto_apply,
        conflicts=conflicts,
        new_rows=list(new_rows_by_alias.values()),
    )
