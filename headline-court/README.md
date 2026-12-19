# Headline Court

Shows where news outlets contradict each other on one story. Design: `../docs/designs/headline-court.md`.

## Setup

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Create `.env` in this folder with `OPENAI_API_KEY=...` (it is git-ignored).

## articles/sources.json

One entry per outlet. The key is the outlet name and also names its text file, `articles/<outlet>.txt`. Enter `published` by hand from the article page (ISO 8601):

```json
{
  "Outlet A": {"url": "https://example.com/story", "published": "2026-12-14T09:30:00+05:30"}
}
```
