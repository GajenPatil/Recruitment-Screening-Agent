import re
from urllib.parse import urlsplit

_LABEL = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\*\*|__)?(?:portfolio|personal website|project site)\b", re.I
)
_URL = re.compile(r"https://[^\s)\]>]+", re.I)
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}", re.I)


def portfolio_links(resume: str) -> list[str]:
    """Return explicitly labeled HTTPS links for manual review, without fetching them."""
    links: list[str] = []
    for line in resume.splitlines():
        if not _LABEL.match(line):
            continue
        for match in _URL.finditer(line):
            url = match.group().rstrip(".,;")
            if len(url) > 1000 or "\\" in url or any(ord(char) < 33 for char in url):
                continue
            try:
                parsed = urlsplit(url)
                host = (parsed.hostname or "").lower()
                if not _HOST.fullmatch(host) or parsed.netloc.lower() != host:
                    continue
                if any(
                    host == domain or host.endswith(f".{domain}")
                    for domain in ("github.com", "github.io", "githubusercontent.com", "localhost")
                ):
                    continue
            except ValueError:
                continue
            if url not in links:
                links.append(url)
            if len(links) == 3:
                return links
    return links
