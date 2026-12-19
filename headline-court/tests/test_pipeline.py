"""Unit tests for the deterministic parts of the pipeline. No network, no LLM.

Run:  pytest
"""

import pytest

from build_case import JudgedFact, validate_facts
from grounding import anchor_quote, number_is_grounded, reason_is_grounded, split_sentences

ARTICLE = (
    "The flood killed 12 residents, officials said. "
    "At least 40 people were left dead by the flood, according to Mr. Rao.\n\n"
    "Rescue teams arrived on Tuesday."
)
SENTENCES = split_sentences(ARTICLE)
FIRST = "The flood killed 12 residents, officials said."


# ------------------------------------------------- quote anchoring (premise 4, D9)

@pytest.mark.parametrize("quote, expected", [
    pytest.param(FIRST, FIRST, id="exact"),
    pytest.param("The flood killed 12 residents, officials said.".replace(",", "\u00a0,"), FIRST, id="nbsp"),
    pytest.param("\u201cThe flood killed 12 residents\u201d", FIRST, id="curly-quotes-trimmed"),
    pytest.param("the flood killed 12 residents", FIRST, id="trimmed-lowercase"),
    pytest.param("The flood killed 12 residents, official said.", FIRST, id="light-rewording"),
    pytest.param("according to Mr. Rao. Rescue teams arrived on Tuesday.",
                 "At least 40 people were left dead by the flood, according to Mr. Rao. Rescue teams arrived on Tuesday.",
                 id="merged-pair"),
    pytest.param("The government confirmed 100 deaths.", None, id="invented"),
    pytest.param("", None, id="empty"),
])
def test_anchor_quote_returns_article_text_or_none(quote, expected):
    assert anchor_quote(quote, SENTENCES) == expected


def test_anchored_quote_is_always_verbatim_article_text():
    for quote in ["the flood killed 12 residents", "The flood killed 12 residents, official said."]:
        anchored = anchor_quote(quote, SENTENCES)
        assert anchored in ARTICLE.replace("\n\n", " ")


# --------------------------------------------------- number grounding (D4, OV-5)

@pytest.mark.parametrize("number, text, expected", [
    pytest.param(12, "The flood killed 12 residents.", True, id="plain"),
    pytest.param(15, "The flood killed 12 residents.", False, id="wrong-number"),
    pytest.param(12000, "About 12,000 were evacuated.", True, id="comma"),
    pytest.param(120000, "Some 1,20,000 people moved.", True, id="indian-grouping"),
    pytest.param(1_200_000, "Damage put at 1.2 million rupees.", True, id="million-scaled"),
    pytest.param(1.2, "Damage put at 1.2 million rupees.", True, id="million-coefficient"),
    pytest.param(30_000_000, "The state released 3 crore.", True, id="crore"),
    pytest.param(5e9, "A 5bn package was announced.", True, id="bn"),
    pytest.param(40, "Forty people died.", True, id="number-word"),
    pytest.param(14, "The flood began on 14 Dec.", False, id="date-ignored"),
    pytest.param(2026, "In 2026 the dam failed.", False, id="year-ignored"),
    pytest.param(4, "Channel 4 reported deaths.", False, id="outlet-name-ignored"),
    pytest.param(12, "12 may have died, officials say.", True, id="may-is-not-a-month"),
])
def test_number_is_grounded(number, text, expected):
    assert number_is_grounded(number, text, ignore=("Channel 4",)) is expected


QUOTES = ["The flood killed 12 residents.", "At least 40 people were left dead."]


@pytest.mark.parametrize("reason, expected", [
    pytest.param("A reports 12 deaths; B reports at least 40.", True, id="numbers-in-quotes"),
    pytest.param("A reports 15 deaths; B reports 40.", False, id="hallucinated-number"),
    pytest.param("Channel 4 reports 40 while A reports 12.", True, id="outlet-digit-ignored"),
    pytest.param("B's figure of 40 came 6 hours later.", True, id="duration-ignored"),
    pytest.param("A (9:30 am) says 12; B (6 pm) says 40.", True, id="clock-times-ignored"),
    pytest.param("Outlets disagree on the toll.", True, id="no-numbers"),
])
def test_reason_is_grounded(reason, expected):
    assert reason_is_grounded(reason, QUOTES, ignore=("Channel 4",)) is expected


# ------------------------------------------------------- fact validation (step 6)

CLAIMS = [
    {"id": "c1", "outlet": "A", "subject": "Flood", "predicate": "killed", "object": "residents", "number": 12, "quote": QUOTES[0]},
    {"id": "c2", "outlet": "B", "subject": "people", "predicate": "left dead", "object": "", "number": 40, "quote": QUOTES[1]},
    {"id": "c3", "outlet": "A", "subject": "Flood", "predicate": "began", "object": "Tuesday", "number": None, "quote": "It began Tuesday."},
    {"id": "c4", "outlet": "A", "subject": "PM", "predicate": "blamed", "object": "Agency", "number": None, "quote": "PM blamed Agency."},
    {"id": "c5", "outlet": "B", "subject": "PM", "predicate": "blamed", "object": "Ministry", "number": None, "quote": "PM blamed Ministry."},
]


def judged(ids, status="contradict", reason="A and B differ.", subject="Flood", label="death toll"):
    return JudgedFact(claim_ids=ids, subject=subject, label=label, status=status, reason=reason)


@pytest.mark.parametrize("fact, stat", [
    pytest.param(judged(["c1", "c9"]), "dropped_unknown_id", id="unknown-id"),
    pytest.param(judged(["c1", "c1"]), "dropped_unknown_id", id="repeated-id"),
    pytest.param(judged([]), "dropped_unknown_id", id="empty"),
    pytest.param(judged(["c3", "c4"]), "dropped_one_outlet", id="single-outlet"),
])
def test_invalid_facts_are_dropped_and_claims_become_unique(fact, stat):
    facts, stats = validate_facts([fact], CLAIMS, ["A", "B"])
    assert stats[stat] == 1
    assert all(f["status"] == "unique" for f in facts)
    assert sorted(i for f in facts for i in f["claim_ids"]) == ["c1", "c2", "c3", "c4", "c5"]


def test_claim_in_two_facts_keeps_the_first():
    facts, stats = validate_facts([judged(["c1", "c2"]), judged(["c1", "c5"])], CLAIMS, ["A", "B"])
    assert stats["dropped_reused_claim"] == 1
    assert facts[0]["claim_ids"] == ["c1", "c2"]


def test_every_claim_is_in_exactly_one_fact_with_sequential_ids():
    facts, _ = validate_facts([judged(["c1", "c2"]), judged(["c4", "c5"], label="who is blamed")], CLAIMS, ["A", "B"])
    claim_ids = [i for f in facts for i in f["claim_ids"]]
    assert sorted(claim_ids) == ["c1", "c2", "c3", "c4", "c5"] and len(claim_ids) == len(set(claim_ids))
    assert [f["id"] for f in facts] == ["f1", "f2", "f3"]
    assert facts[2] == {
        "id": "f3", "subject": "Flood", "objects": ["Tuesday"], "label": "began",
        "status": "unique", "claim_ids": ["c3"], "reason": "Only A reports this.",
    }


@pytest.mark.parametrize("status, expected", [
    ("contradict", "Outlets disagree on death toll."),
    ("agree", "Outlets agree on death toll."),
])
def test_reason_with_ungrounded_number_is_replaced(status, expected):
    facts, stats = validate_facts([judged(["c1", "c2"], status=status, reason="A says 99.")], CLAIMS, ["A", "B"])
    assert facts[0]["reason"] == expected
    assert stats["reasons_replaced"] == 1


def test_subject_not_in_claims_falls_back_to_a_claim_subject():
    facts, _ = validate_facts([judged(["c4", "c5"], subject="Invented Body")], CLAIMS, ["A", "B"])
    assert facts[0]["subject"] == "PM"
    assert facts[0]["objects"] == ["Agency", "Ministry"]


# ------------------------------------------------- sentence splitting (abbreviations)

@pytest.mark.parametrize("text, expected", [
    pytest.param("Rescue operations at the Chinakuri No. 3 coal mine were halted. Repairs began.",
                 ["Rescue operations at the Chinakuri No. 3 coal mine were halted.", "Repairs began."], id="no-number"),
    pytest.param("The toll was confirmed by Mr. Rao. Dr. Sen disagreed.",
                 ["The toll was confirmed by Mr. Rao.", "Dr. Sen disagreed."], id="titles"),
    pytest.param("It is run by Innovative Mining Projects Pvt. Ltd. Police arrested three.",
                 ["It is run by Innovative Mining Projects Pvt. Ltd.", "Police arrested three."], id="pvt-ltd"),
    pytest.param("- Eastern Coalfields said 23 bodies had been recovered.\n• Three were arrested.",
                 ["Eastern Coalfields said 23 bodies had been recovered.", "Three were arrested."], id="bullets"),
])
def test_split_sentences_keeps_abbreviations_and_drops_bullets(text, expected):
    assert split_sentences(text) == expected


def test_quote_with_abbreviation_anchors_to_the_whole_sentence():
    text = "Rescue operations at the Chinakuri No. 3 coal mine were halted, as the death toll rose to 42. Repairs began."
    assert anchor_quote("the death toll rose to 42", split_sentences(text)) == split_sentences(text)[0]


# -------------------------------------------------- one claim per figure, no repeats

def test_extract_claims_keeps_one_claim_per_figure_and_drops_repeats():
    from build_case import ExtractedClaim, ExtractedClaims, extract_claims
    from sources import Source

    sentence = "In total, 23 bodies have been recovered so far and 19 others have yet to be brought to the surface."

    class FakeLLM:
        def with_structured_output(self, schema):
            return self

        def invoke(self, prompt):
            draft = lambda n, p: ExtractedClaim(subject="bodies", predicate=p, object="", number=n, quote=sentence)
            return ExtractedClaims(claims=[draft(23, "recovered"), draft(19, "yet to be brought up"), draft(23, "recovered")])

    claims, stats = extract_claims(FakeLLM(), Source("AP", "https://ap.example", "2026-12-18"), sentence)
    assert [(c["number"], c["predicate"]) for c in claims] == [(23, "recovered"), (19, "yet to be brought up")]
    assert stats["duplicates"] == 1


AP_SENTENCES = split_sentences(
    "In total, 23 bodies have been recovered so far and 19 others have yet to be brought to the surface, the company said. "
    "Police have named seven people, including the private company's owner, as suspects."
)


@pytest.mark.parametrize("quote, expected", [
    pytest.param("23 bodies have been recovered so far and 19 others have yet to be brought to the surface.",
                 AP_SENTENCES[0], id="trimmed-comma-turned-period"),
    pytest.param("- 23 bodies have been recovered so far", AP_SENTENCES[0], id="leading-bullet"),
    pytest.param("Police have named seven people, including the private mine operator's owner, as suspects.",
                 AP_SENTENCES[1], id="close-rewording-stores-article-sentence"),
    pytest.param("Police named seven people as suspects after the explosion.", None, id="loose-rewording-dropped"),
    pytest.param("and 19 others.", None, id="short-fragment-needs-exact-punctuation"),
])
def test_anchor_quote_trimmed_quotes(quote, expected):
    assert anchor_quote(quote, AP_SENTENCES) == expected
