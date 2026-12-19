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

## Extract claims

```
python build_case.py          # writes out/claims.json; reuses it on later runs
python build_case.py --fresh  # re-extract (costs API calls)
```

For each outlet it prints how many claims were kept, how many were dropped because their quote is not in the article, how many quotes were matched to the article's own sentence, and how many numbers were removed because they are not in their quote. Every quote in `out/claims.json` is the article's own text.

## articles/sources.json

One entry per outlet. The key is the outlet name and also names its text file, `articles/<outlet>.txt`. Enter `published` by hand from the article page (ISO 8601):

```json
{
  "Outlet A": {"url": "https://example.com/story", "published": "2026-12-14T09:30:00+05:30"}
}
```
