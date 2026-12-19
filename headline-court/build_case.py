"""Turn the saved articles into a case file. Offline: reads articles/*.txt only.

Stage 1: extract claims from each article, anchor every quote to the article's
own text, keep only numbers that appear in their quote, and normalize entity
names. Writes out/claims.json. Reused on later runs unless you pass --fresh.

Stage 2: one judge call over all claims groups them into facts (agree or
contradict), then deterministic validation; every remaining claim becomes a
"unique" fact. Writes out/case.generated.json on every run.

build_case.py never writes case.json: copy out/case.generated.json to
case.json yourself and review it there (you may only delete facts or downgrade
contradict to agree/unique).

Usage:  python build_case.py [--fresh] [--story "Coastal flood, 14 Dec"]
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from collections import Counter
from typing import Literal

from grounding import anchor_quote, number_is_grounded, reason_is_grounded, split_sentences
from sources import Source, SourcesError, load_sources

MODEL = "gpt-4o-mini"  # repo convention (Week 3 KG scripts), temperature 0
MAX_CLAIMS_PER_ARTICLE = 25
OUT_DIR = Path(__file__).parent / "out"
CLAIMS_FILE = OUT_DIR / "claims.json"
CASE_FILE = OUT_DIR / "case.generated.json"


# ---------------------------------------------------------------- LLM schemas
# The LLM never fills in `outlet` or `id`; code sets them (OV-9).

class ExtractedClaim(BaseModel):
    subject: str = Field(description="The entity the claim is about, e.g. 'Flood', 'Ministry of Works'.")
    predicate: str = Field(description="Short verb phrase, e.g. 'killed', 'allocated', 'blamed'.")
    object: str = Field(description="What the predicate applies to, e.g. 'residents', 'Disaster Agency'.")
    number: float | None = Field(description="The figure stated in the claim (count, amount, percent), or null if none.")
    quote: str = Field(description="The single sentence from the article that states this claim, copied exactly.")


class ExtractedClaims(BaseModel):
    claims: list[ExtractedClaim]


class EntityAlias(BaseModel):
    name: str = Field(description="A name exactly as given in the input list.")
    canonical: str = Field(description="The one name to use for this entity.")


class EntityMap(BaseModel):
    aliases: list[EntityAlias]


class JudgedFact(BaseModel):
    claim_ids: list[str] = Field(description="Ids of the claims (from at least two different outlets) about this one specific point.")
    subject: str = Field(description="The entity this point is about, using a subject or object name from those claims.")
    label: str = Field(description="Short name for the point, e.g. 'death toll', 'who is blamed'.")
    outlet_figures: str = Field(
        default="",
        description="Before deciding: what each outlet states on this point, one short clause per outlet "
                    "with its figure or answer, e.g. 'A: 41 recovered; B: 34 recovered'."
    )
    status: Literal["agree", "contradict"] = Field(
        description="contradict if the outlets' figures or answers in outlet_figures are incompatible."
    )
    reason: str = Field(description="One sentence naming the outlets and what each reports.")


class Judgement(BaseModel):
    facts: list[JudgedFact]


EXTRACT_PROMPT = """You extract factual claims from one news article.

Return at most {max_claims} claims: the article's most specific, checkable facts.
Prefer numbers (deaths, injuries, amounts, percentages, dates of events), who is
blamed or held responsible, and concrete events. Skip opinion, background and
quotes that state no fact.

For each claim, `quote` must be one sentence copied exactly from the article:
same words, same order, no paraphrasing, no joining of sentences.

Each claim states ONE fact with at most one figure in `number`. If a sentence gives
several figures about different things (e.g. "23 bodies were recovered and 19 are
still underground"), make one claim per figure, each with the same full quote.
Do not repeat a claim.

Article from {outlet}:
---
{article}
---"""

NORMALIZE_PROMPT = """These names come from several news articles about the same story.
Some refer to the same entity with different wording (e.g. "PM Modi", "Narendra Modi",
"the Prime Minister"). Return an alias entry for every name in the list, mapping it to
one canonical name. Use the clearest full name as the canonical name. Names that refer
to different entities must keep different canonical names. Do not merge a person with
their organisation.

Names:
{names}"""

JUDGE_PROMPT = """You compare claims that different news outlets make about the same story.

Group claims that are about the SAME specific point (for example "the death toll", "who is
blamed for the collapse", "the amount of aid announced"), even when they use different
subjects or wording ("The flood killed 12" and "40 people died" are both the death toll).
Each group must contain claims from at least two different outlets. Leave a claim out if no
other outlet addresses its point. Put each claim in at most one group.

Keep points apart:
- Counts of different things are different points, even in one sentence: "bodies recovered"
  and "still missing / still underground" are two points, not one.
- Different events are different points: an accident in 1958 and a flood in 1995 are not
  the same point as each other or as the current story, even if both give a death toll.
- subject: the entity the point is about (e.g. the mine, the operator, the police), not an
  organisation that is only the source of the figure.

For each group set:
- outlet_figures: first write what each outlet states on the point (its figure or answer).
- status "contradict" if the outlets report incompatible facts (different numbers, different
  people blamed, one says it happened and another says it did not); "agree" if they are
  compatible, even with different wording or precision ("40" vs "about 40"). A vague amount
  contradicts an exact figure it rules out: "more than a dozen" vs "eight" is a contradiction.
  Two different figures for the same count ("41 recovered" vs "34 recovered") are ALWAYS
  "contradict", even if the publish times may explain them; say so in the reason instead.
- reason: one sentence naming each outlet and what it reports. Use only numbers that appear
  in the quotes. If the difference is likely explained by when the articles were published
  (an earlier and a later figure), say so, e.g. "Outlet B's figure came 6 hours later".

Outlets and publish times:
{outlets}

Claims:
{claims}"""


# -------------------------------------------------------------------- stage 1

def make_llm(model: str = MODEL):
    from langchain_openai import ChatOpenAI  # imported here so tests need no API key
    return ChatOpenAI(model=model, temperature=0)


def extract_claims(llm, source: Source, article: str) -> tuple[list[dict], dict]:
    """Extract, anchor and ground one outlet's claims. Returns (claims, stats)."""
    prompt = EXTRACT_PROMPT.format(max_claims=MAX_CLAIMS_PER_ARTICLE, outlet=source.outlet, article=article)
    result: ExtractedClaims = llm.with_structured_output(ExtractedClaims).invoke(prompt)
    drafts = result.claims[:MAX_CLAIMS_PER_ARTICLE]

    sentences = split_sentences(article)
    stats = {"extracted": len(drafts), "dropped": 0, "re_anchored": 0, "numbers_dropped": 0, "duplicates": 0}
    claims, seen = [], set()
    for draft in drafts:
        anchored = anchor_quote(draft.quote, sentences)
        if anchored is None:
            stats["dropped"] += 1
            continue
        if anchored != draft.quote.strip():
            stats["re_anchored"] += 1

        number = draft.number
        if number is not None and not number_is_grounded(number, anchored, ignore=(source.outlet,)):
            number = None
            stats["numbers_dropped"] += 1

        # The same sentence may carry several claims, one per figure; an exact repeat is dropped.
        key = (anchored, number, draft.predicate.strip().casefold())
        if key in seen:
            stats["duplicates"] += 1
            continue
        seen.add(key)

        claims.append({
            "outlet": source.outlet,
            "subject": draft.subject.strip(),
            "predicate": draft.predicate.strip(),
            "object": draft.object.strip(),
            "number": number,
            "quote": anchored,
        })
    return claims, stats


def normalize_entities(llm, claims: list[dict]) -> dict[str, str]:
    """Map every subject/object name to a canonical name (one LLM call)."""
    names = sorted(({c["subject"] for c in claims} | {c["object"] for c in claims}) - {""})
    if not names:
        return {}
    prompt = NORMALIZE_PROMPT.format(names="\n".join(f"- {n}" for n in names))
    result: EntityMap = llm.with_structured_output(EntityMap).invoke(prompt)
    mapping = {a.name: a.canonical.strip() for a in result.aliases if a.name in names and a.canonical.strip()}
    return {n: mapping.get(n, n) for n in names}  # names the LLM skipped keep their own name


def run_stage1(llm, sources: list[Source]) -> dict:
    claims, per_outlet = [], {}
    for source in sources:
        article = source.text_path.read_text(encoding="utf-8")
        outlet_claims, stats = extract_claims(llm, source, article)
        claims.extend(outlet_claims)
        per_outlet[source.outlet] = stats
        print(
            f"  {source.outlet}: {stats['extracted']} extracted, {len(outlet_claims)} kept "
            f"({stats['dropped']} dropped: quote not in article, {stats['re_anchored']} re-anchored, "
            f"{stats['numbers_dropped']} numbers removed: not in quote, {stats['duplicates']} duplicates)"
        )

    canonical = normalize_entities(llm, claims)
    for i, claim in enumerate(claims, start=1):
        claim["id"] = f"c{i}"
        claim["subject"] = canonical.get(claim["subject"], claim["subject"])
        claim["object"] = canonical.get(claim["object"], claim["object"])

    return {
        "model": MODEL,
        "outlets": [{"name": s.outlet, "url": s.url, "published": s.published} for s in sources],
        "claims": [{"id": c.pop("id"), **c} for c in claims],
        "stats": per_outlet,
    }


# -------------------------------------------------------------------- stage 2

def judge(llm, claims_doc: dict) -> list[JudgedFact]:
    """One judge call over all claims (D6), with publish times (D7)."""
    outlets = "\n".join(f"- {o['name']}: published {o['published']}" for o in claims_doc["outlets"])
    claims = "\n".join(
        f"[{c['id']}] {c['outlet']}: \"{c['quote']}\""
        + (f" (number: {c['number']:g})" if c["number"] is not None else "")
        for c in claims_doc["claims"]
    )
    result: Judgement = llm.with_structured_output(Judgement).invoke(
        JUDGE_PROMPT.format(outlets=outlets, claims=claims)
    )
    return result.facts


def validate_facts(judged: list[JudgedFact], claims: list[dict], outlet_names: list[str]) -> tuple[list[dict], dict]:
    """Step 6 plus D4. Deterministic: returns (facts, stats).

    - Drop a fact with an unknown claim id, a repeated id, or claims from only one outlet.
    - A claim belongs to at most one fact; the first fact to use it keeps it.
    - A reason citing a number found in none of the fact's quotes is replaced (D4).
    - Every claim left over becomes a one-claim "unique" fact.
    """
    by_id = {c["id"]: c for c in claims}
    used: set[str] = set()
    stats = {"judged": len(judged), "dropped_unknown_id": 0, "dropped_one_outlet": 0,
             "dropped_reused_claim": 0, "reasons_replaced": 0}
    facts = []

    for jf in judged:
        ids = jf.claim_ids
        if not ids or len(set(ids)) != len(ids) or any(i not in by_id for i in ids):
            stats["dropped_unknown_id"] += 1
            continue
        if any(i in used for i in ids):
            stats["dropped_reused_claim"] += 1
            continue
        members = [by_id[i] for i in ids]
        if len({c["outlet"] for c in members}) < 2:
            stats["dropped_one_outlet"] += 1
            continue

        names = {c["subject"] for c in members} | {c["object"] for c in members}
        subject = jf.subject.strip()
        if subject not in names:
            subject = Counter(c["subject"] for c in members).most_common(1)[0][0]
        label = jf.label.strip() or members[0]["predicate"]
        reason = jf.reason.strip()
        if not reason or not reason_is_grounded(reason, [c["quote"] for c in members], ignore=tuple(outlet_names)):
            verb = "disagree" if jf.status == "contradict" else "agree"
            reason = f"Outlets {verb} on {label}."
            stats["reasons_replaced"] += 1

        used.update(ids)
        facts.append({
            "subject": subject,
            "objects": sorted({c["object"] for c in members if c["object"] and c["object"] != subject}),
            "label": label,
            "status": jf.status,
            "claim_ids": list(ids),
            "reason": reason,
        })

    for claim in claims:
        if claim["id"] not in used:
            facts.append({
                "subject": claim["subject"],
                "objects": [claim["object"]] if claim["object"] and claim["object"] != claim["subject"] else [],
                "label": claim["predicate"],
                "status": "unique",
                "claim_ids": [claim["id"]],
                "reason": f"Only {claim['outlet']} reports this.",
            })

    for i, fact in enumerate(facts, start=1):
        fact["id"] = f"f{i}"
    return [{"id": f.pop("id"), **f} for f in facts], stats


def run_stage2(llm, claims_doc: dict, story: str) -> dict:
    judged = judge(llm, claims_doc)
    outlet_names = [o["name"] for o in claims_doc["outlets"]]
    facts, stats = validate_facts(judged, claims_doc["claims"], outlet_names)
    entities = sorted({f["subject"] for f in facts} | {o for f in facts for o in f["objects"]})
    counts = Counter(f["status"] for f in facts)
    print(
        f"  judge returned {stats['judged']} facts; dropped {stats['dropped_unknown_id']} (unknown ids), "
        f"{stats['dropped_one_outlet']} (one outlet only), {stats['dropped_reused_claim']} (claim already used); "
        f"{stats['reasons_replaced']} reasons replaced (number not in quotes)"
    )
    print(f"  {counts['contradict']} contradict, {counts['agree']} agree, {counts['unique']} unique")
    return {
        "story": story,
        "model": claims_doc.get("model", MODEL),
        "outlets": claims_doc["outlets"],
        "entities": entities,
        "claims": claims_doc["claims"],
        "facts": facts,
        "stats": {"extraction": claims_doc.get("stats", {}), "judge": stats},
    }


def write_json(path: Path, data: dict) -> None:
    """Write via a temp file so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


# ----------------------------------------------------------------------- main

def check_inputs() -> list[Source]:
    """Exit with a clear message if the key, sources.json or an article is missing."""
    load_dotenv(Path(__file__).parent / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("Error: OPENAI_API_KEY is not set. Put OPENAI_API_KEY=... in headline-court/.env")
    try:
        sources = load_sources()
    except SourcesError as exc:
        sys.exit(f"Error: {exc}")
    if len(sources) < 2:
        sys.exit("Error: articles/sources.json needs at least 2 outlets to compare.")
    missing = [s.outlet for s in sources if not s.text_path.exists()]
    if missing:
        sys.exit(
            "Error: no article text for: " + ", ".join(missing)
            + ". Run fetch_articles.py or paste the text into articles/<outlet>.txt."
        )
    return sources


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fresh", action="store_true", help="re-extract claims even if out/claims.json exists")
    parser.add_argument("--story", default="", help='story title shown in the app, e.g. "Coastal flood, 14 Dec"')
    parser.add_argument("--judge-model", default=MODEL,
                        help=f"model for the single judge call (default {MODEL}); extraction always uses {MODEL}")
    args = parser.parse_args()

    sources = check_inputs()
    llm = None

    if CLAIMS_FILE.exists() and not args.fresh:
        claims_doc = json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))
        print(f"Reusing out/claims.json ({len(claims_doc['claims'])} claims). Use --fresh to re-extract.")
        stale = {s.outlet for s in sources} ^ {o["name"] for o in claims_doc["outlets"]}
        if stale:
            print(f"Warning: sources.json changed since extraction ({', '.join(sorted(stale))}). Run with --fresh.")
    else:
        print("Extracting claims...")
        llm = make_llm()
        claims_doc = run_stage1(llm, sources)
        write_json(CLAIMS_FILE, claims_doc)
        print(f"Wrote out/claims.json ({len(claims_doc['claims'])} claims).")

    if len({c["outlet"] for c in claims_doc["claims"]}) < 2:
        sys.exit("Error: fewer than 2 outlets have claims left, so there is nothing to compare.")

    print("Judging...")
    judge_llm = llm if (llm is not None and args.judge_model == MODEL) else make_llm(args.judge_model)
    case = run_stage2(judge_llm, claims_doc, args.story)
    case["judge_model"] = args.judge_model
    write_json(CASE_FILE, case)
    print("Wrote out/case.generated.json. Copy it to case.json, then review it (remove-only).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
