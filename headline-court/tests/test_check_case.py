"""Tests for check_case.py: gold matching (including alternative snippets) and malformed gold."""

import json

import pytest

import check_case as cc

CASE = {
    "outlets": [{"name": "A"}, {"name": "B"}],
    "claims": [
        {"id": "c1", "outlet": "A", "quote": "The death toll has reached 42, with rescue teams recovering 34 bodies."},
        {"id": "c2", "outlet": "B", "quote": "Rescuers have recovered 41 bodies."},
    ],
    "facts": [{"id": "f1", "status": "contradict", "claim_ids": ["c1", "c2"], "label": "bodies recovered"}],
}


@pytest.mark.parametrize("side_a, found", [
    ("recovering 34 bodies", True),
    (["bodies to 34", "recovering 34 bodies"], True),   # either wording counts
    (["bodies to 34"], False),
    ("RECOVERING 34 BODIES", True),                     # case-insensitive
])
def test_gold_side_accepts_one_snippet_or_alternatives(side_a, found):
    item = {"label": "bodies recovered", "sides": {"A": side_a, "B": "recovered 41 bodies"}}
    assert (cc.find_gold_fact(item, CASE) is not None) is found


def test_gold_needs_a_contradict_fact():
    case = json.loads(json.dumps(CASE))
    case["facts"][0]["status"] = "agree"
    item = {"sides": {"A": "34 bodies", "B": "41 bodies"}}
    assert cc.find_gold_fact(item, case) is None


@pytest.mark.parametrize("gold", [
    [],
    [{"sides": {"A": "x"}}],                       # one outlet
    [{"sides": {"A": "x", "B": ""}}],              # empty snippet
    [{"sides": {"A": "x", "B": ["y", 3]}}],        # non-string alternative
    [{"sides": {"A": "x", "B": []}}],              # empty list
])
def test_malformed_gold_is_rejected(tmp_path, monkeypatch, gold):
    path = tmp_path / "gold.json"
    path.write_text(json.dumps(gold), encoding="utf-8")
    monkeypatch.setattr(cc, "GOLD_FILE", path)
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    with pytest.raises(cc.CheckError):
        cc.load_gold()
