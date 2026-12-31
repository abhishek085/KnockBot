"""Web search through our own SearXNG container (search/), for when a site's own search isn't enough.

No account and no key. It asks public search engines, so what a bot searches for does leave this computer.
"""
import logging
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("knockbot.search")
SHOWN = 8
NOTHING = "The search didn't work just now. Go straight to a site likely to have the answer instead."


class Search:
    def __init__(self, url):
        self.url = url.rstrip("/")

    async def ready(self):
        try:
            async with httpx.AsyncClient(timeout=2) as http:
                return (await http.get(f"{self.url}/healthz")).status_code == 200
        except httpx.HTTPError:
            return False

    async def find(self, query):
        """The best results as text, or plain words about what went wrong. The log never has the query."""
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.get(f"{self.url}/search", params={"q": query[:400], "format": "json"})
            data = r.json() if r.status_code == 200 else None
            found = [x for x in data["results"] if self._good(x)][:SHOWN]
            silent = [str(e[0]) for e in data.get("unresponsive_engines", [])]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            log.warning("search failed error=%s", type(e).__name__)
            return NOTHING
        log.info("searched results=%s silent=%s", len(found), ",".join(silent) or "none")
        if not found:
            return NOTHING if silent else "Nothing found. Try other words."
        return "\n\n".join(f"{i}. {self._line(x['title'], 150)}\n{x['url']}\n{self._line(x.get('content'), 300)}".rstrip() for i, x in enumerate(found, 1))

    @staticmethod
    def _good(x):
        try:
            parts = urlsplit(x["url"])
            return parts.scheme in ("http", "https") and "." in (parts.hostname or "") and len(x["url"]) <= 500 and bool(x["title"])
        except (ValueError, KeyError, TypeError):
            return False

    @staticmethod
    def _line(text, most):
        return " ".join(str(text or "").split())[:most]
