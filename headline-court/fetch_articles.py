"""Download each outlet's article from articles/sources.json and save its main
body text to articles/<outlet>.txt.

An existing .txt file is never overwritten unless you pass --force, so text
you pasted in by hand is safe. If a site blocks the request, needs
JavaScript, or the extracted text looks too short, open the article in a
browser and paste the body text into articles/<outlet>.txt yourself.

Usage:  python fetch_articles.py [--force]
"""

import argparse
import sys

import requests
import trafilatura

from sources import Source, SourcesError, load_sources

# Same browser header as the Headlines assignment (headlines.py).
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

# Below this many characters the extraction is almost certainly a paywall,
# cookie banner or JavaScript shell rather than the article.
MIN_ARTICLE_CHARS = 800


def extract_body(html: str) -> str | None:
    """Return the article's main text, or None if nothing usable was found."""
    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    if not text or len(text.strip()) < MIN_ARTICLE_CHARS:
        return None
    return text.strip()


def fetch_one(source: Source, force: bool) -> str:
    """Fetch one outlet. Returns a status word: saved, kept or failed."""
    path = source.text_path
    if path.exists() and not force:
        print(f"[kept]   {source.outlet}: {path.name} already exists (use --force to re-fetch)")
        return "kept"

    try:
        response = requests.get(source.url, headers=HEADERS, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"[FAILED] {source.outlet}: could not download ({exc})")
        return "failed"

    body = extract_body(response.text)
    if body is None:
        print(
            f"[FAILED] {source.outlet}: no article text found "
            f"(blocked, paywalled or JavaScript-only page)"
        )
        return "failed"

    path.write_text(body + "\n", encoding="utf-8")
    print(f"[saved]  {source.outlet}: {len(body)} chars -> {path.name}")
    return "saved"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="re-fetch and overwrite existing .txt files")
    args = parser.parse_args()

    try:
        sources = load_sources()
    except SourcesError as exc:
        print(f"Error: {exc}")
        return 2
    if not sources:
        print("articles/sources.json has no outlets yet. Add them first (see README.md).")
        return 2

    results = {s.outlet: fetch_one(s, args.force) for s in sources}

    failed = [outlet for outlet, status in results.items() if status == "failed"]
    if failed:
        print("\nPaste the article body by hand for:")
        for outlet in failed:
            print(f"  articles/{outlet}.txt")
        return 1
    print("\nAll outlets have article text. Read each file once to check it is the article.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
