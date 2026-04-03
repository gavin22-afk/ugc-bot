from __future__ import annotations

import httpx

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def make_client(timeout: float = 15.0, follow_redirects: bool = True) -> httpx.Client:
    return httpx.Client(
        headers=HEADERS,
        timeout=timeout,
        follow_redirects=follow_redirects,
    )
