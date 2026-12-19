"""Single owner of articles/sources.json: the outlet list, URLs, publish times
and each outlet's text-file path. fetch_articles.py and build_case.py both
read outlets through here, so the outlet list lives in one place."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ARTICLES_DIR = Path(__file__).parent / "articles"
SOURCES_FILE = ARTICLES_DIR / "sources.json"

# Characters Windows does not allow in file names.
_BAD_NAME_CHARS = set('<>:"/\\|?*')


class SourcesError(Exception):
    """sources.json is missing or malformed."""


@dataclass(frozen=True)
class Source:
    outlet: str
    url: str
    published: str  # ISO 8601, entered by hand

    @property
    def text_path(self) -> Path:
        return ARTICLES_DIR / f"{self.outlet}.txt"


def load_sources(path: Path = SOURCES_FILE) -> list[Source]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SourcesError(f"{path} not found.")
    except json.JSONDecodeError as exc:
        raise SourcesError(f"{path} is not valid JSON: {exc}")

    if not isinstance(raw, dict):
        raise SourcesError(f"{path} must be a JSON object of outlet name -> details.")

    sources = []
    for outlet, entry in raw.items():
        where = f'{path.name}: outlet "{outlet}"'
        if not outlet.strip() or any(c in _BAD_NAME_CHARS for c in outlet):
            raise SourcesError(f'{where}: name must be non-empty and avoid <>:"/\\|?*')
        if not isinstance(entry, dict):
            raise SourcesError(f'{where}: expected {{"url": ..., "published": ...}}')
        url, published = entry.get("url"), entry.get("published")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise SourcesError(f"{where}: url must start with http:// or https://")
        if not isinstance(published, str):
            raise SourcesError(f"{where}: published is required (ISO 8601, e.g. 2026-12-14T09:30:00+05:30)")
        try:
            datetime.fromisoformat(published)
        except ValueError:
            raise SourcesError(f"{where}: published {published!r} is not ISO 8601")
        sources.append(Source(outlet=outlet, url=url, published=published))
    return sources
