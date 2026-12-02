"""Async HTTP with per-host limits, retries and backoff."""
from __future__ import annotations

import asyncio
import logging
import random
from collections import defaultdict
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

USER_AGENT = "jobs-puller/1.0 (+https://github.com/Koteswararao-Gutta/Jobs-Puller)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    def __init__(self, url: str, status: int | None, msg: str = ""):
        super().__init__(f"{status} {url} {msg}".strip())
        self.url, self.status = url, status


class Http:
    """One shared client. `per_host` caps parallel requests to any single host."""

    def __init__(self, per_host: int = 8, total: int = 64, timeout: float = 30.0, retries: int = 3):
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=10.0),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
            limits=httpx.Limits(max_connections=total, max_keepalive_connections=total),
            http2=False,
        )
        self.retries = retries
        self._host_sem: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(per_host))
        self.stats = defaultdict(int)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    async def request(self, method: str, url: str, *, allow_404: bool = False, retries: int | None = None, **kw) -> httpx.Response | None:
        host = urlsplit(url).hostname or ""
        last: Exception | None = None
        retries = self.retries if retries is None else retries
        for attempt in range(retries + 1):
            async with self._host_sem[host]:
                try:
                    resp = await self.client.request(method, url, **kw)
                except (httpx.TransportError, httpx.TimeoutException) as e:
                    last = FetchError(url, None, type(e).__name__)
                    resp = None
            self.stats["requests"] += 1
            if resp is not None:
                if resp.status_code < 400:
                    return resp
                if resp.status_code == 404 and allow_404:
                    return None
                if resp.status_code not in RETRY_STATUS:
                    raise FetchError(url, resp.status_code)
                last = FetchError(url, resp.status_code)
                wait = _retry_after(resp)
            else:
                wait = None
            if attempt < retries:
                self.stats["retries"] += 1
                await asyncio.sleep(wait if wait is not None else (2 ** attempt) + random.random())
        raise last or FetchError(url, None)

    async def get_json(self, url: str, **kw):
        resp = await self.request("GET", url, **kw)
        return None if resp is None else resp.json()

    async def post_json(self, url: str, body: dict, **kw):
        resp = await self.request("POST", url, json=body, **kw)
        return None if resp is None else resp.json()


def _retry_after(resp: httpx.Response) -> float | None:
    v = resp.headers.get("Retry-After")
    try:
        return min(float(v), 60.0) if v else None
    except ValueError:
        return None
