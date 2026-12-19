"""Turn the saved articles into a case file. Offline: reads articles/*.txt only.

Stage 1 (this file, T3): extract claims from each article, anchor every quote
to the article's own text, keep only numbers that appear in their quote, and
normalize entity names. Writes out/claims.json.

Stage 1 is reused on later runs (it is the slow, costly part) unless you pass
--fresh. build_case.py never writes case.json: you copy and review that by hand.

Usage:  python build_case.py [--fresh]
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from grounding import anchor_quote, number_is_grounded, split_sentences
from sources import Source, SourcesError, load_sources

MODEL = "gpt-4o-mini"  # repo convention (Week 3 KG scripts), temperature 0
MAX_CLAIMS_PER_ARTICLE = 25
OUT_DIR = Path(__file__).parent / "out"
CLAIMS_FILE = OUT_DIR / "claims.json"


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


EXTRACT_PROMPT = """You extract factual claims from one news article.

Return at most {max_claims} claims: the article's most specific, checkable facts.
Prefer numbers (deaths, injuries, amounts, percentages, dates of events), who is
blamed or held responsible, and concrete events. Skip opinion, background and
quotes that state no fact.

For each claim, `quote` must be one sentence copied exactly from the article:
same words, same order, no paraphrasing, no joining of sentences.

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


# -------------------------------------------------------------------- stage 1

def make_llm():
    from langchain_openai import ChatOpenAI  # imported here so tests need no API key
    return ChatOpenAI(model=MODEL, temperature=0)


def extract_claims(llm, source: Source, article: str) -> tuple[list[dict], dict]:
    """Extract, anchor and ground one outlet's claims. Returns (claims, stats)."""
    prompt = EXTRACT_PROMPT.format(max_claims=MAX_CLAIMS_PER_ARTICLE, outlet=source.outlet, article=article)
    result: ExtractedClaims = llm.with_structured_output(ExtractedClaims).invoke(prompt)
    drafts = result.claims[:MAX_CLAIMS_PER_ARTICLE]

    sentences = split_sentences(article)
    stats = {"extracted": len(drafts), "dropped": 0, "re_anchored": 0, "numbers_dropped": 0}
    claims = []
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
            f"{stats['numbers_dropped']} numbers removed: not in quote)"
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
    args = parser.parse_args()

    sources = check_inputs()

    if CLAIMS_FILE.exists() and not args.fresh:
        case = json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))
        print(f"Reusing out/claims.json ({len(case['claims'])} claims). Use --fresh to re-extract.")
        stale = {s.outlet for s in sources} ^ {o["name"] for o in case["outlets"]}
        if stale:
            print(f"Warning: sources.json changed since extraction ({', '.join(sorted(stale))}). Run with --fresh.")
    else:
        print("Extracting claims...")
        case = run_stage1(make_llm(), sources)
        write_json(CLAIMS_FILE, case)
        print(f"Wrote out/claims.json ({len(case['claims'])} claims).")

    # Stage 2 (judge, validate, write out/case.generated.json) is task T4.
    return 0


if __name__ == "__main__":
    sys.exit(main())
