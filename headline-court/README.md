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
```

1. **Extract** (`out/claims.json`, reused unless `--fresh`). Per outlet it prints how many claims were kept, dropped because their quote is not in the article, matched to the article's own sentence, and how many numbers were removed because they are not in their quote. Every quote is the article's own text.
2. **Judge** (`out/case.generated.json`, rewritten every run). One AI call groups claims from different outlets into facts (`agree` or `contradict`), using the publish times. Invalid groups are dropped, reasons that cite a number not in the quotes are replaced with a generic one, and every claim left over becomes a `unique` fact.

Then copy `out/case.generated.json` to `case.json` and review it. You may only **delete** facts or **downgrade** `contradict` to `agree`/`unique`. Never add or upgrade one.

## articles/sources.json

One entry per outlet. The key is the outlet name and also names its text file, `articles/<outlet>.txt`. Enter `published` by hand from the article page (ISO 8601):

```json
{
  "Outlet A": {"url": "https://example.com/story", "published": "2026-12-14T09:30:00+05:30"}
}
```
