"""Turn case.json into what the app shows. No Streamlit here, so it can be tested.

Graph model (design doc): entity nodes are circles; fact nodes are diamonds
(red = contradict, grey = agree, dashed = unique). Edges run subject -> fact
and fact -> each object. By default only contradictions are drawn (D10).
"""

import json
import math
from datetime import datetime
from pathlib import Path

import networkx as nx

CASE_FILE = Path(__file__).parent / "case.json"
DEFAULT_SHOW = ("contradict",)
ENTITY_PREFIX = "e:"  # entity node ids never collide with fact ids ("f1", ...)


class CaseError(Exception):
    """case.json is missing or not in the expected shape."""


def load_case(path: Path = CASE_FILE) -> dict:
    try:
        case = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CaseError(
            "case.json not found. Run `python build_case.py`, copy out/case.generated.json "
            "to case.json, review it (remove-only) and run `python check_case.py`."
        )
    except json.JSONDecodeError as exc:
        raise CaseError(f"case.json is not valid JSON: {exc}")
    if not isinstance(case, dict) or not all(isinstance(case.get(k), list) for k in ("outlets", "claims", "facts")):
        raise CaseError("case.json needs 'outlets', 'claims' and 'facts' lists (see out/case.generated.json).")
    claim_ids = {c.get("id") for c in case["claims"]}
    for fact in case["facts"]:
        missing = set(fact.get("claim_ids", [])) - claim_ids
        if missing:
            raise CaseError(f"fact {fact.get('id')} refers to claims not in case.json: {', '.join(sorted(missing))}")
    return case


def entity_id(name: str) -> str:
    return ENTITY_PREFIX + name


def build_graph(case: dict, show: tuple[str, ...] = DEFAULT_SHOW) -> nx.DiGraph:
    """Fact nodes with a status in `show`, plus the entities they touch.

    Nodes and edges are added in sorted order so the graph (and therefore the
    seeded layout) is identical on every Streamlit rerun (D11).
    """
    graph = nx.DiGraph()
    facts = sorted((f for f in case["facts"] if f["status"] in show), key=lambda f: _fact_order(f["id"]))
    entities = sorted({f["subject"] for f in facts} | {o for f in facts for o in f.get("objects", [])})
    for name in entities:
        graph.add_node(entity_id(name), kind="entity", label=name)
    for fact in facts:
        graph.add_node(fact["id"], kind="fact", label=fact["label"], status=fact["status"], reason=fact["reason"])
        graph.add_edge(entity_id(fact["subject"]), fact["id"])
        for obj in sorted(set(fact.get("objects", [])) - {fact["subject"]}):
            graph.add_edge(fact["id"], entity_id(obj))
    return graph


def _fact_order(fact_id: str):
    digits = fact_id.lstrip("f")
    return (0, int(digits)) if digits.isdigit() else (1, fact_id)


def layout(graph: nx.DiGraph, seed: int = 7) -> dict[str, tuple[float, float]]:
    """Fixed, seeded positions: the graph never reshuffles on a rerun (D11).

    A contradictions-only graph is mostly small separate clusters (one fact and
    its entities). A single spring layout pushes those to the corners and
    squashes each one, so each cluster is laid out on its own and the clusters
    are placed on a grid, largest first.
    """
    undirected = graph.to_undirected()
    clusters = sorted((sorted(c) for c in nx.connected_components(undirected)), key=lambda c: (-len(c), c[0]))
    if not clusters:
        return {}
    radius = {i: 70.0 + 35.0 * (len(c) - 1) ** 0.5 for i, c in enumerate(clusters)}
    cell = 2 * max(radius.values()) + 140.0
    columns = math.ceil(math.sqrt(len(clusters)))
    positions = {}
    for i, nodes in enumerate(clusters):
        cx, cy = (i % columns) * cell, (i // columns) * cell
        if len(nodes) == 1:
            local = {nodes[0]: (0.0, 0.0)}
        else:
            local = nx.spring_layout(undirected.subgraph(nodes), seed=seed, scale=radius[i])
        for node, (x, y) in local.items():
            positions[node] = (round(cx + float(x), 1), round(cy + float(y), 1))
    return positions


def charges(case: dict) -> list[tuple[str, str]]:
    """(fact id, "Charge N: <subject> — <label>") for each contradiction, in fact order."""
    contradictions = sorted((f for f in case["facts"] if f["status"] == "contradict"), key=lambda f: _fact_order(f["id"]))
    return [(f["id"], f"Charge {i}: {f['subject']} — {f['label']}") for i, f in enumerate(contradictions, start=1)]


def witnesses(case: dict, fact: dict) -> list[dict]:
    """One witness per outlet in the fact, in sources order, with that outlet's verbatim quotes."""
    claims = {c["id"]: c for c in case["claims"]}
    members = [claims[i] for i in fact["claim_ids"] if i in claims]
    result = []
    for outlet in case["outlets"]:
        quotes = [c["quote"] for c in members if c["outlet"] == outlet["name"]]
        if quotes:
            result.append({
                "outlet": outlet["name"],
                "url": outlet.get("url", ""),
                "published": format_published(outlet.get("published", "")),
                "quotes": list(dict.fromkeys(quotes)),  # same sentence twice -> shown once
            })
    return result


def format_published(value: str) -> str:
    """'2026-12-14T09:30:00+05:30' -> '14 Dec 2026, 09:30 (UTC+05:30)'. Unparseable -> as given."""
    if not value:
        return "publish time unknown"
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        return value
    if len(value) <= 10:  # date only
        return f"{when.day} {when:%b %Y}"
    text = f"{when.day} {when:%b %Y, %H:%M}"
    if when.utcoffset() is not None:
        offset = when.strftime("%z")
        text += f" (UTC{offset[:3]}:{offset[3:]})"
    return text
