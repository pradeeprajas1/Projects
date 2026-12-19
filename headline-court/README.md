# Headline Court

Shows where news outlets contradict each other on one story. Design: `../docs/designs/headline-court.md`.

## Setup

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Create `.env` in this folder with `OPENAI_API_KEY=...` (it is git-ignored).

## Fetch the articles

```
python fetch_articles.py          # saves articles/<outlet>.txt; never overwrites an existing file
python fetch_articles.py --force  # re-fetch and overwrite
```

If an outlet fails (blocked, paywalled or JavaScript-only), open the article in a browser and paste its body text into `articles/<outlet>.txt`. Either way, read each file once to check it is the article.

## Build the case

```
python build_case.py --story "Coastal flood, 14 Dec"   # first run: extract + judge
python build_case.py                                   # later runs: reuse out/claims.json, judge again
python build_case.py --fresh                           # re-extract too (costs more API calls)
python build_case.py --judge-model gpt-4o              # stronger model for the one judge call (default gpt-4o-mini)
```

1. **Extract** (`out/claims.json`, reused unless `--fresh`). Per outlet it prints how many claims were kept, dropped because their quote is not in the article, matched to the article's own sentence, and how many numbers were removed because they are not in their quote. Every quote is the article's own text.
2. **Judge** (`out/case.generated.json`, rewritten every run). One AI call groups claims from different outlets into facts (`agree` or `contradict`), using the publish times. Invalid groups are dropped, reasons that cite a number not in the quotes are replaced with a generic one, and every claim left over becomes a `unique` fact.

Then copy `out/case.generated.json` to `case.json` and review it. You may only **delete** facts or **downgrade** `contradict` to `agree`/`unique`. Never add or upgrade one.

## Run the tests

```
pytest
```

Unit tests for quote anchoring, number checks and fact validation. No network or API key needed.

## Check against your hand-found contradictions

List the contradictions you found by hand in `articles/gold.json` (outlet names as in `sources.json`, snippets copied from each article):

```json
[
  {"label": "death toll",
   "sides": {"Outlet A": "killed 12 residents", "Outlet B": "40 people were left dead"}}
]
```

If an outlet states the fact in more than one sentence, give a list of snippets for that side, e.g. `"Outlet A": ["killed 12 residents", "a toll of 12"]`. Any one of them counts.

```
python check_case.py              # gold check on out/case.generated.json; if case.json exists,
                                  # also checks your edits were remove-only and the gold survived
python check_case.py --extracted  # were the gold quotes extracted at all?
```

If a gold contradiction is missed, `--extracted` tells you where: not extracted means tune the extraction prompt; extracted but missed means tune the judge prompt. Spend at most 1 hour tuning, then switch story or ship with the real contradictions found.

## Run the app

```
streamlit run app.py
```

Reads `case.json` only, so it works with no internet and no API key. The graph shows only the contradictions (red diamonds) by default; the sidebar adds agreements (grey) and single-outlet claims (dashed). Click a red diamond, or pick it from the **Charges** list, to see each outlet's own sentence, its publish time and a link to the article. The grey "Clerk's note" above the cards is the AI's one-line summary.

To rehearse with another case file: set `HEADLINE_COURT_CASE=path/to/case.json` before `streamlit run app.py`.

## articles/sources.json

One entry per outlet. The key is the outlet name and also names its text file, `articles/<outlet>.txt`. Enter `published` by hand from the article page (ISO 8601):

```json
{
  "Outlet A": {"url": "https://example.com/story", "published": "2026-12-14T09:30:00+05:30"}
}
```
