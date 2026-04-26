"""Unit tests for src/merge_engine.py. Pure logic, no openpyxl/pytest fixtures needed."""

from src.merge_engine import (
    classify_changes,
    compute_diff,
    normalize,
)


MASTER_FIELDS = ["Alias", "Name", "Level", "Comment"]
MASTER_ALIASES = ["NPC_001", "NPC_002", "NPC_003"]


def _master_values():
    return {
        ("NPC_001", "Alias"): "NPC_001", ("NPC_001", "Name"): "Goblin",  ("NPC_001", "Level"): "10", ("NPC_001", "Comment"): "",
        ("NPC_002", "Alias"): "NPC_002", ("NPC_002", "Name"): "Orc",     ("NPC_002", "Level"): "20", ("NPC_002", "Comment"): "",
        ("NPC_003", "Alias"): "NPC_003", ("NPC_003", "Name"): "Skeleton",("NPC_003", "Level"): "30", ("NPC_003", "Comment"): "",
    }


def _worker_values_from(master, edits):
    out = dict(master)
    for (alias, fld), v in edits.items():
        out[(alias, fld)] = v
    return out


def test_case_a_single_worker_change_auto_applies():
    master = _master_values()
    w1 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    diff = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "재덕")
    result = classify_changes(master, {"재덕": diff})
    assert len(result.auto_apply) == 1
    assert result.auto_apply[0].alias == "NPC_001"
    assert result.auto_apply[0].field == "Level"
    assert result.auto_apply[0].new_value == "11"
    assert result.conflicts == []
    assert result.new_rows == []


def test_case_b_same_value_two_workers_auto_applies():
    master = _master_values()
    w1 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    w2 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "재덕")
    d2 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w2, "지원")
    result = classify_changes(master, {"재덕": d1, "지원": d2})
    assert len(result.auto_apply) == 1
    assert result.auto_apply[0].new_value == "11"
    assert result.conflicts == []


def test_case_c_conflicting_values_surface_in_conflicts():
    master = _master_values()
    w1 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    w2 = _worker_values_from(master, {("NPC_001", "Level"): "12"})
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "재덕")
    d2 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w2, "지원")
    result = classify_changes(master, {"재덕": d1, "지원": d2})
    assert result.auto_apply == []
    assert len(result.conflicts) == 1
    c = result.conflicts[0]
    assert c.alias == "NPC_001"
    assert c.field == "Level"
    assert c.master_value == "10"
    assert ("재덕", "11") in c.proposals
    assert ("지원", "12") in c.proposals
    assert not c.is_resolved()


def test_case_d_new_alias_in_one_worker_becomes_new_row():
    master = _master_values()
    w_aliases = MASTER_ALIASES + ["NPC_NEW1"]
    w1 = dict(master)
    w1[("NPC_NEW1", "Alias")] = "NPC_NEW1"
    w1[("NPC_NEW1", "Name")] = "Boss"
    w1[("NPC_NEW1", "Level")] = "99"
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, w_aliases, w1, "재덕")
    result = classify_changes(master, {"재덕": d1})
    assert len(result.new_rows) == 1
    nr = result.new_rows[0]
    assert nr.alias == "NPC_NEW1"
    assert nr.sources == {"재덕": {"Alias": "NPC_NEW1", "Name": "Boss", "Level": "99"}}
    assert result.conflicts == []


def test_case_d_same_new_alias_two_workers_with_field_conflict():
    master = _master_values()
    w_aliases = MASTER_ALIASES + ["NPC_NEW1"]
    w1 = dict(master)
    w1[("NPC_NEW1", "Alias")] = "NPC_NEW1"
    w1[("NPC_NEW1", "Name")] = "Boss재덕"
    w1[("NPC_NEW1", "Level")] = "99"
    w2 = dict(master)
    w2[("NPC_NEW1", "Alias")] = "NPC_NEW1"
    w2[("NPC_NEW1", "Name")] = "Boss지원"
    w2[("NPC_NEW1", "Level")] = "99"
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, w_aliases, w1, "재덕")
    d2 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, w_aliases, w2, "지원")
    result = classify_changes(master, {"재덕": d1, "지원": d2})
    assert len(result.new_rows) == 1
    field_conflicts = [c for c in result.conflicts if c.alias == "NPC_NEW1"]
    fields_in_conflict = {c.field for c in field_conflicts}
    assert "Name" in fields_in_conflict
    assert "Level" not in fields_in_conflict


def test_master_extra_columns_in_worker_are_ignored():
    master = _master_values()
    w1 = dict(master)
    w1[("NPC_001", "BonusField_NotInMaster")] = "ignored"
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "재덕")
    result = classify_changes(master, {"재덕": d1})
    assert result.auto_apply == []
    assert result.conflicts == []
    assert result.new_rows == []


def test_master_missing_columns_in_worker_keeps_master_value():
    master = _master_values()
    w1 = {k: v for k, v in master.items() if k != ("NPC_001", "Comment")}
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "재덕")
    result = classify_changes(master, {"재덕": d1})
    assert result.auto_apply == []
    assert result.conflicts == []


def test_normalization_int_vs_string_not_a_conflict():
    assert normalize(5) == normalize("5") == "5"
    assert normalize(None) == normalize("") == normalize("   ") == ""


def test_normalization_whitespace_only_equals_empty():
    master = {("A", "f"): normalize(None)}
    worker = {("A", "f"): normalize("   ")}
    d = compute_diff(["A"], ["f"], master, ["A"], worker, "w1")
    result = classify_changes(master, {"w1": d})
    assert result.auto_apply == []
    assert result.conflicts == []


def test_three_workers_two_match_one_differs_is_conflict():
    master = _master_values()
    w1 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    w2 = _worker_values_from(master, {("NPC_001", "Level"): "11"})
    w3 = _worker_values_from(master, {("NPC_001", "Level"): "99"})
    d1 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w1, "a")
    d2 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w2, "b")
    d3 = compute_diff(MASTER_ALIASES, MASTER_FIELDS, master, MASTER_ALIASES, w3, "c")
    result = classify_changes(master, {"a": d1, "b": d2, "c": d3})
    assert result.auto_apply == []
    assert len(result.conflicts) == 1
    c = result.conflicts[0]
    proposals_values = {v for _, v in c.proposals}
    assert proposals_values == {"11", "99"}
