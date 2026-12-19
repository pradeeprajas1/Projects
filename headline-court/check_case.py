"""Check the pipeline against your hand-found contradictions (articles/gold.json).

  python check_case.py              gold check on out/case.generated.json, plus, if
                                    case.json exists, the remove-only check on your
                                    hand edits and the gold check on case.json
  python check_case.py --extracted  were the gold quotes extracted into out/claims.json
                                    at all? (tells you whether a miss happened at
                                    extraction or at judging)

Exit code 0 = all checks pass, 1 = a check failed, 2 = a file is missing or malformed.
"""

import argparse
import json
import sys
from pathlib import Path

from grounding import normalize_text

ROOT = Path(__file__).parent
GOLD_FILE = ROOT / "articles" / "gold.json"
CLAIMS_FILE = ROOT / "out" / "claims.json"
GENERATED_FILE = ROOT / "out" / "case.generated.json"
CASE_FILE = ROOT / "case.json"

# Hand edits may only move a fact down this ladder (D3).
STATUS_RANK = {"unique": 0, "agree": 1, "contradict": 2}

GOLD_FORMAT = """articles/gold.json lists the contradictions you found by hand, e.g.
[
  {"label": "death toll",
   "sides": {"Outlet A": "killed 12 residents", "Outlet B": "40 people were left dead"}}
]
Each side is the outlet name (as in sources.json) and a short snippet copied from that
outlet's article, or a list of snippets if the outlet states the fact in more than one place. A gold contradiction needs at least two outlets."""


class CheckError(Exception):
    """A required file is missing or malformed (exit code 2)."""


def load_json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CheckError(f"{path.relative_to(ROOT)} not found ({what}).")
    except json.JSONDecodeError as exc:
        raise CheckError(f"{path.relative_to(ROOT)} is not valid JSON: {exc}")


def load_gold() -> list[dict]:
    gold = load_json(GOLD_FILE, "your hand-found contradictions")
    if not isinstance(gold, list) or not gold:
        raise CheckError("articles/gold.json has no contradictions yet.\n\n" + GOLD_FORMAT)
    for i, item in enumerate(gold, start=1):
        sides = item.get("sides") if isinstance(item, dict) else None
        if (not isinstance(sides, dict) or len(sides) < 2
                or not all(_snippets(s) for s in sides.values())):
            raise CheckError(f"gold.json item {i} is malformed.\n\n" + GOLD_FORMAT)
    return gold


def _snippets(side) -> list[str]:
    """A side is one snippet or a list of alternatives (an outlet may state a fact twice)."""
    items = [side] if isinstance(side, str) else side if isinstance(side, list) else []
    if not all(isinstance(x, str) and x.strip() for x in items):
        return []
    return items


def _has(quote: str, snippet) -> bool:
    text = normalize_text(quote).casefold()
    return any(normalize_text(s).casefold() in text for s in _snippets(snippet))


def gold_name(item: dict, i: int) -> str:
    return item.get("label") or f"gold #{i}"


def check_unknown_outlets(gold: list[dict], outlets: set[str], where: str) -> list[str]:
    problems = []
    for i, item in enumerate(gold, start=1):
        unknown = set(item["sides"]) - outlets
        if unknown:
            problems.append(f"{gold_name(item, i)}: outlet(s) {', '.join(sorted(unknown))} not in {where}")
    return problems


def find_gold_fact(item: dict, case: dict) -> dict | None:
    """The contradict fact covering every side of a gold contradiction, if any."""
    claims = {c["id"]: c for c in case["claims"]}
    for fact in case["facts"]:
        if fact.get("status") != "contradict":
            continue
        members = [claims[i] for i in fact["claim_ids"] if i in claims]
        if all(any(c["outlet"] == outlet and _has(c["quote"], snippet) for c in members)
               for outlet, snippet in item["sides"].items()):
            return fact
    return None


def check_gold_in_case(gold: list[dict], case: dict, name: str) -> bool:
    print(f"\nGold contradictions in {name}:")
    problems = check_unknown_outlets(gold, {o["name"] for o in case["outlets"]}, name)
    for p in problems:
        print(f"  [FAIL] {p}")
    ok = not problems
    for i, item in enumerate(gold, start=1):
        if set(item["sides"]) - {o["name"] for o in case["outlets"]}:
            continue
        fact = find_gold_fact(item, case)
        if fact:
            print(f"  [ok]   {gold_name(item, i)} -> {fact['id']} ({fact.get('label', '')})")
        else:
            ok = False
            print(f"  [MISS] {gold_name(item, i)}: no contradict fact contains all of its sides")
    return ok


def check_extracted(gold: list[dict], claims_doc: dict) -> bool:
    print("\nGold quotes in out/claims.json (extraction only):")
    problems = check_unknown_outlets(gold, {o["name"] for o in claims_doc["outlets"]}, "out/claims.json")
    for p in problems:
        print(f"  [FAIL] {p}")
    ok = not problems
    for i, item in enumerate(gold, start=1):
        for outlet, snippet in item["sides"].items():
            hits = [c["id"] for c in claims_doc["claims"] if c["outlet"] == outlet and _has(c["quote"], snippet)]
            if hits:
                print(f"  [ok]   {gold_name(item, i)} / {outlet}: {', '.join(hits)}")
            else:
                ok = False
                print(f'  [MISS] {gold_name(item, i)} / {outlet}: no claim quotes {" or ".join(map(repr, _snippets(snippet)))}')
    if not ok:
        print("  A miss here means extraction lost it: tune the extraction prompt, not the judge.")
    return ok


def check_remove_only(case: dict, generated: dict) -> bool:
    """D3: case.json may only delete facts or downgrade them; quotes never change."""
    print("\nRemove-only check (case.json against out/case.generated.json):")
    gen_facts = {f["id"]: f for f in generated["facts"]}
    gen_claims = {c["id"]: c for c in generated["claims"]}
    errors, warnings = [], []

    for cid, claim in ((c["id"], c) for c in case["claims"]):
        gen = gen_claims.get(cid)
        if gen is None:
            errors.append(f"claim {cid} is not in the generated file (added by hand)")
        elif (claim["quote"], claim["outlet"]) != (gen["quote"], gen["outlet"]):
            errors.append(f"claim {cid}: quote or outlet was edited")
        elif claim.get("number") != gen.get("number"):
            errors.append(f"claim {cid}: number was edited")

    case_claim_ids = {c["id"] for c in case["claims"]}
    for fact in case["facts"]:
        fid = fact["id"]
        gen = gen_facts.get(fid)
        if gen is None:
            errors.append(f"fact {fid} is not in the generated file (added by hand)")
            continue
        if sorted(fact["claim_ids"]) != sorted(gen["claim_ids"]):
            errors.append(f"fact {fid}: claim_ids were changed")
        missing = set(fact["claim_ids"]) - case_claim_ids
        if missing:
            errors.append(f"fact {fid}: refers to claims deleted from case.json ({', '.join(sorted(missing))})")
        rank, gen_rank = STATUS_RANK.get(fact["status"]), STATUS_RANK.get(gen["status"])
        if rank is None:
            errors.append(f"fact {fid}: unknown status {fact['status']!r}")
        elif rank > gen_rank:
            errors.append(f"fact {fid}: upgraded from {gen['status']} to {fact['status']}")
        if fact.get("reason") != gen.get("reason") and fact["status"] == gen["status"]:
            warnings.append(f"fact {fid}: reason text was edited (keep the AI's wording, or downgrade the fact)")

    for e in errors:
        print(f"  [FAIL] {e}")
    for w in warnings:
        print(f"  [warn] {w}")
    if not errors:
        kept = sum(f["status"] == "contradict" for f in case["facts"])
        print(f"  [ok]   only deletions/downgrades; {kept} contradiction(s) shown in the app")
    return not errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--extracted", action="store_true", help="check out/claims.json instead of the judged output")
    args = parser.parse_args()

    try:
        gold = load_gold()
        if args.extracted:
            ok = check_extracted(gold, load_json(CLAIMS_FILE, "run build_case.py first"))
        else:
            generated = load_json(GENERATED_FILE, "run build_case.py first")
            ok = check_gold_in_case(gold, generated, "out/case.generated.json")
            if CASE_FILE.exists():
                case = load_json(CASE_FILE, "your reviewed copy")
                ok = check_remove_only(case, generated) and ok
                ok = check_gold_in_case(gold, case, "case.json") and ok
            else:
                print("\ncase.json not created yet: copy out/case.generated.json to case.json, review it, then re-run this check.")
    except CheckError as exc:
        print(f"Error: {exc}")
        return 2
    except (KeyError, TypeError) as exc:
        print(f"Error: a case or claims file is missing an expected field ({exc}).")
        return 2

    print("\nPASS" if ok else "\nFAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
