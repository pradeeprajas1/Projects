import sys
from datetime import datetime
import requests
from bs4 import BeautifulSoup

URL = "https://www.thehindu.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


def fetch_top_headlines(url: str, limit: int = 5) -> list[str]:
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"Error fetching {url}: {exc}")
        sys.exit(1)

    soup = BeautifulSoup(response.text, "html.parser")
    items = soup.find_all("h3")

    headlines: list[str] = []
    seen: set[str] = set()

    for item in items:
        text = " ".join(item.get_text(strip=True).split())
        if not text or text in seen:
            continue
        seen.add(text)
        headlines.append(text)
        if len(headlines) == limit:
            break

    return headlines


def main() -> None:
    headlines = fetch_top_headlines(URL, limit=5)

    if not headlines:
        print("No headlines found.")
        return

    lines = [f"{i}. {headline}" for i, headline in enumerate(headlines, 1)]
    if len(headlines) < 5:
        lines.append(f"\nNote: Only {len(headlines)} headline(s) found on the page.")

    output = "\n".join(lines)
    print(output)

    current_date = datetime.now().strftime("%d-%b-%Y")
    filename = f"Top 5 Headlines - {current_date}.txt"

    with open(filename, "w", encoding="utf-8") as file:
        file.write(output + "\n")

    print(f"\nSaved output to: {filename}")


if __name__ == "__main__":
    main()