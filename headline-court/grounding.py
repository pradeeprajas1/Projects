"""Deterministic checks that keep the AI honest. No network, no LLM.

- Quote anchoring (D9): every quote shown on screen is the article's own text.
- Number grounding (D4): a number survives only if it appears in its quote.
"""

import re
import unicodedata
from difflib import SequenceMatcher

ANCHOR_THRESHOLD = 0.9  # D9: minimum similarity between an AI quote and the article text

_CHAR_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ",
})


def normalize_text(text: str) -> str:
    """NFKC, straight quotes and dashes, collapsed whitespace (Finding 5)."""
    text = unicodedata.normalize("NFKC", text).translate(_CHAR_MAP)
    return re.sub(r"\s+", " ", text).strip()


# A sentence ends at . ! or ? (optionally followed by a closing quote or bracket)
# when the next sentence starts with a capital, digit, quote or bracket.
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9])")
# A period after these is not a sentence end ("No. 3", "Mr. Rao", "Lt. Gen. Singh").
# Company suffixes (Ltd., Inc., Co.) are left out: they often do end a sentence.
_ABBREVIATIONS = {
    "no", "nos", "mr", "mrs", "ms", "dr", "prof", "st", "mt", "sr", "jr", "gen", "lt", "col",
    "maj", "capt", "sgt", "cmdr", "adm", "gov", "sen", "rep", "hon", "rev", "smt", "shri",
    "vs", "pvt", "approx", "fig", "vol", "dept", "est", "inspr", "insp", "supt", "dist",
}
_BULLET = re.compile(r"^(?:[-•*–]\s+)+")


def split_sentences(article: str) -> list[str]:
    """Split article text into sentences, keeping the article's own wording.

    Paragraph breaks always end a sentence; a period after a known abbreviation
    ("Chinakuri No. 3", "Mr. Singh") does not. A leading list marker ("- ") is
    layout, not the outlet's words, and is dropped. anchor_quote also tries
    adjacent pairs, for abbreviations this list misses.
    """
    sentences = []
    for paragraph in re.split(r"\n\s*\n|\n", article):
        paragraph = _BULLET.sub("", paragraph.strip())  # "- fact" in a list: the dash is layout
        if not paragraph:
            continue
        start = 0
        for match in _SENTENCE_END.finditer(paragraph):
            last_word = re.search(r"([A-Za-z]+)\.\W*$", paragraph[start:match.start()])
            if last_word and last_word.group(1).lower() in _ABBREVIATIONS:
                continue  # "Chinakuri No. 3", "Mr. Rao": not a sentence end
            piece = paragraph[start:match.start()].strip()
            if piece:
                sentences.append(piece)
            start = match.end()
        if paragraph[start:].strip():
            sentences.append(paragraph[start:].strip())
    return sentences


def anchor_quote(quote: str, sentences: list[str], threshold: float = ANCHOR_THRESHOLD) -> str | None:
    """Return the article text that the AI's quote came from, or None.

    Candidates are single sentences and adjacent pairs (the AI sometimes merges
    two). A candidate matches if the normalized quote appears inside it word for
    word (the AI trimmed it) or if their similarity is at least `threshold`
    (the AI lightly reworded it). The best match is returned in the article's
    own wording, so only real article text is ever displayed.
    """
    # Case is ignored for matching only. Quote marks the AI wraps around its
    # quote are not part of the article sentence, so they are stripped.
    q = _BULLET.sub("", normalize_text(quote).strip("\"' ")).casefold()
    if not q:
        return None
    # A trimmed quote often swaps the article's "," for a closing "." ("...to the
    # surface." inside "...to the surface, the company said."): the words are exact,
    # so containment ignores trailing punctuation. Very short fragments must still
    # pass the similarity test against a whole sentence.
    core = q.rstrip(".,;:!? ")
    contained_ok = len(core.split()) >= 4
    candidates = list(sentences)
    candidates += [f"{a} {b}" for a, b in zip(sentences, sentences[1:])]

    best, best_score = None, 0.0
    for candidate in candidates:
        c = normalize_text(candidate).casefold()
        if q in c or (contained_ok and core in c):
            # Prefer the shortest candidate containing the whole quote.
            score = 1.0 + len(q) / len(c)
        else:
            matcher = SequenceMatcher(None, q, c, autojunk=False)
            if matcher.quick_ratio() < threshold:
                continue
            score = matcher.ratio()
            if score < threshold:
                continue
        if score > best_score:
            best, best_score = candidate, score
    return best


_SCALES = {
    "k": 1e3, "thousand": 1e3,
    "lakh": 1e5, "lakhs": 1e5,
    "m": 1e6, "mn": 1e6, "million": 1e6, "millions": 1e6,
    "crore": 1e7, "crores": 1e7,
    "b": 1e9, "bn": 1e9, "billion": 1e9, "billions": 1e9,
    "trillion": 1e12,
}
_WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100, "dozen": 12,
}
# "may" is left out on purpose: in "12 may have died" it is a verb, and dropping
# a real number is worse than keeping the day of a "14 May" date.
_MONTHS = (
    "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|"
    "june|july|august|september|october|november|december"
)
# Dates like "14 Dec", "Dec 14", "December 14, 2026" and bare years 1900-2099.
_DATE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b\.?(?:,?\s+\d{{4}})?"
    rf"|\b(?:{_MONTHS})\b\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?"
    r"|\b(?:19|20)\d{2}\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)"  # 12 | 1,200,000 | 1,20,000 | 1.2
    r"\s*(" + "|".join(sorted(_SCALES, key=len, reverse=True)) + r")?\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"\b(" + "|".join(_WORD_NUMBERS) + r")\b", re.IGNORECASE)


def numbers_in(text: str, ignore: tuple[str, ...] = ()) -> set[float]:
    """Every number written in `text`, as floats (OV-5).

    Handles commas (Western and Indian grouping), decimals, scale words
    ("1.2 million", "3 crore", "5bn") and number words ("forty"). For a scaled
    number both values count, so "1.2 million" matches 1.2 and 1200000.
    Dates, years and any string in `ignore` (e.g. outlet names such as
    "Channel 4") are removed first.
    """
    text = normalize_text(text)
    for phrase in ignore:
        text = re.sub(re.escape(normalize_text(phrase)), " ", text, flags=re.IGNORECASE)
    text = _DATE.sub(" ", text)

    found: set[float] = set()
    for digits, scale in _NUMBER.findall(text):
        value = float(digits.replace(",", ""))
        found.add(value)
        if scale:
            found.add(value * _SCALES[scale.lower()])
    for word in _WORD.findall(text):
        found.add(float(_WORD_NUMBERS[word.lower()]))
    return found


def _same_number(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(b))


def number_is_grounded(number: float, text: str, ignore: tuple[str, ...] = ()) -> bool:
    """True if `number` is written somewhere in `text`."""
    return any(_same_number(number, n) for n in numbers_in(text, ignore))


# Clock times and durations ("9:30 am", "6 pm", "six hours later") belong to the
# publish times the judge is given (D7), not to the facts, so a reason may cite them.
_TIME = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)(?!\w)"
    r"|\b\d{1,2}:\d{2}\b"
    r"|\b(?:\d+(?:\.\d+)?|" + "|".join(_WORD_NUMBERS) + r")\s+(?:minutes?|mins?|hours?|hrs?|days?)\b",
    re.IGNORECASE,
)


def reason_is_grounded(reason: str, quotes: list[str], ignore: tuple[str, ...] = ()) -> bool:
    """D4: every number in an AI-written reason must appear in one of the quotes.

    Outlet names (pass them in `ignore`), dates, years, clock times and
    durations are not counted as cited numbers.
    """
    cited = numbers_in(_TIME.sub(" ", normalize_text(reason)), ignore)
    available = set().union(*(numbers_in(q, ignore) for q in quotes)) if quotes else set()
    return all(any(_same_number(c, a) for a in available) for c in cited)
