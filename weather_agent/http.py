"""Kleiner HTTP-Helfer (nur Standardbibliothek) mit Retry."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "weather-agent/0.1 (+https://github.com/)"


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, body: str = ""):
        super().__init__(f"HTTP {status} für {url}: {body[:200]}")
        self.status = status
        self.body = body


def get_json(url: str, params: dict | None = None, timeout: float = 20, retries: int = 2) -> dict:
    if params:
        query = urllib.parse.urlencode(
            {k: ",".join(v) if isinstance(v, (list, tuple)) else v for k, v in params.items()}
        )
        url = f"{url}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            # 4xx (ausser 429) nicht wiederholen
            if 400 <= e.code < 500 and e.code != 429:
                raise HttpError(e.code, url, body) from e
            last_exc = HttpError(e.code, url, body)
        except (urllib.error.URLError, TimeoutError) as e:
            last_exc = e
        time.sleep(1.5 * (attempt + 1))
    raise last_exc  # type: ignore[misc]
