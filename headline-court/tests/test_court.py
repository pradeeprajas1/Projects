"""Tests for court.py: graph building (D10), stable layout (D11), witnesses and charges."""

import json

import pytest

from court import CaseError, build_graph, charges, entity_id, format_published, layout, load_case, witnesses

CASE = {
    "story": "Coastal flood",
    "outlets": [
        {"name": "A", "url": "https://a.example/x", "published": "2026-12-14T09:30:00+05:30"},
        {"name": "B", "url": "https://b.example/y", "published": "2026-12-14"},
    ],
    "claims": [
        {"id": "c1", "outlet": "A", "subject": "Flood", "predicate": "killed", "object": "residents", "number": 12, "quote": "The flood killed 12 residents."},
        {"id": "c2", "outlet": "B", "subject": "Flood", "predicate": "left dead", "object": "", "number": 40, "quote": "At least 40 people were left dead."},
        {"id": "c3", "outlet": "A", "subject": "PM", "predicate": "blamed", "object": "Agency", "number": None, "quote": "The PM blamed the Agency."},
        {"id": "c4", "outlet": "B", "subject": "PM", "predicate": "blamed", "object": "Ministry", "number": None, "quote": "The PM blamed the Ministry."},
        {"id": "c5", "outlet": "A", "subject": "Rescue teams", "predicate": "arrived", "object": "Tuesday", "number": None, "quote": "Rescue teams arrived on Tuesday."},
        {"id": "c6", "outlet": "B", "subject": "Rescue teams", "predicate": "arrived", "object": "Tuesday", "number": None, "quote": "Rescuers came Tuesday."},
    ],
    "facts": [
        {"id": "f1", "subject": "Flood", "objects": ["residents"], "label": "death toll", "status": "contradict", "claim_ids": ["c1", "c2"], "reason": "A reports 12; B reports 40."},
        {"id": "f2", "subject": "PM", "objects": ["Agency", "Ministry"], "label": "who is blamed", "status": "contradict", "claim_ids": ["c3", "c4"], "reason": "A: Agency; B: Ministry."},
        {"id": "f3", "subject": "Rescue teams", "objects": ["Tuesday"], "label": "arrival", "status": "agree", "claim_ids": ["c5", "c6"], "reason": "Both say Tuesday."},
        {"id": "f10", "subject": "Flood", "objects": [], "label": "began", "status": "unique", "claim_ids": ["c1"], "reason": "Only A reports this."},
    ],
}


def test_default_graph_shows_only_contradictions_and_their_entities():
    graph = build_graph(CASE)
    facts = sorted(n for n, d in graph.nodes(data=True) if d["kind"] == "fact")
    entities = sorted(d["label"] for _, d in graph.nodes(data=True) if d["kind"] == "entity")
    assert facts == ["f1", "f2"]
    assert entities == ["Agency", "Flood", "Ministry", "PM", "residents"]


@pytest.mark.parametrize("show, expected", [
    (("contradict", "agree"), ["f1", "f2", "f3"]),
    (("contradict", "unique"), ["f1", "f2", "f10"]),
    (("contradict", "agree", "unique"), ["f1", "f2", "f3", "f10"]),
])
def test_toggles_add_agree_and_unique_facts(show, expected):
    graph = build_graph(CASE, show)
    assert [n for n, d in graph.nodes(data=True) if d["kind"] == "fact"] == expected


def test_edges_run_subject_to_fact_to_objects():
    graph = build_graph(CASE)
    assert set(graph.edges()) == {
        (entity_id("Flood"), "f1"), ("f1", entity_id("residents")),
        (entity_id("PM"), "f2"), ("f2", entity_id("Agency")), ("f2", entity_id("Ministry")),
    }


def test_entity_named_like_a_fact_id_does_not_collide():
    case = json.loads(json.dumps(CASE))
    case["facts"][0]["objects"] = ["f2"]
    graph = build_graph(case)
    assert graph.nodes["f2"]["kind"] == "fact" and graph.nodes[entity_id("f2")]["kind"] == "entity"


def test_layout_is_identical_on_every_rerun():
    first = layout(build_graph(CASE))
    second = layout(build_graph(json.loads(json.dumps(CASE))))
    assert first == second and set(first) == set(build_graph(CASE).nodes)


def test_layout_handles_empty_graph():
    assert layout(build_graph({**CASE, "facts": []})) == {}


def test_layout_keeps_separate_clusters_apart():
    graph = build_graph(CASE, ("contradict", "agree", "unique"))
    pos = layout(graph)
    clusters = [{"f1", "f10", entity_id("Flood"), entity_id("residents")},
                {"f2", entity_id("PM"), entity_id("Agency"), entity_id("Ministry")},
                {"f3", entity_id("Rescue teams"), entity_id("Tuesday")}]

    def gap(a, b):
        return min(((pos[m][0] - pos[n][0]) ** 2 + (pos[m][1] - pos[n][1]) ** 2) ** 0.5 for m in a for n in b)

    assert min(gap(a, b) for i, a in enumerate(clusters) for b in clusters[i + 1:]) > 100
    inside = [((pos[m][0] - pos[n][0]) ** 2 + (pos[m][1] - pos[n][1]) ** 2) ** 0.5
              for c in clusters for m in c for n in c if m < n]
    assert min(inside) > 30  # nodes in one cluster do not sit on top of each other


def test_charges_are_numbered_contradictions_in_fact_order():
    assert charges(CASE) == [("f1", "Charge 1: Flood — death toll"), ("f2", "Charge 2: PM — who is blamed")]


def test_witnesses_one_card_per_outlet_with_verbatim_quotes():
    cards = witnesses(CASE, CASE["facts"][0])
    assert [c["outlet"] for c in cards] == ["A", "B"]
    assert cards[0]["quotes"] == ["The flood killed 12 residents."]
    assert cards[0]["published"] == "14 Dec 2026, 09:30 (UTC+05:30)"
    assert cards[1]["published"] == "14 Dec 2026"
    assert cards[1]["url"] == "https://b.example/y"


@pytest.mark.parametrize("value, expected", [
    ("2026-12-14T18:05:00Z", "14 Dec 2026, 18:05 (UTC+00:00)"),
    ("2026-12-14T18:05", "14 Dec 2026, 18:05"),
    ("", "publish time unknown"),
    ("yesterday", "yesterday"),
])
def test_format_published(value, expected):
    assert format_published(value) == expected


@pytest.mark.parametrize("content, message", [
    (None, "case.json not found"),
    ("{not json", "not valid JSON"),
    ('{"outlets": []}', "needs 'outlets', 'claims' and 'facts'"),
    ('{"outlets": [], "claims": [], "facts": [{"id": "f1", "claim_ids": ["c9"]}]}', "c9"),
])
def test_load_case_errors(tmp_path, content, message):
    path = tmp_path / "case.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(CaseError, match=message):
        load_case(path)
