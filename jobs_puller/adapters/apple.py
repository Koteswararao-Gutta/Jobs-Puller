"""Apple jobs. Search and detail pages embed their data as router hydration JSON.

Search is relevance-ranked and fuzzy (every query reports ~all US jobs), so we
stop a query after two pages in a row with no matching title.
"""
from __future__ import annotations

import asyncio
import json
import re
from urllib.parse import urlencode

from ..models import Company, Job

BASE = "https://jobs.apple.com/en-us"
QUERIES = ["machine learning", "AI engineer", "generative AI", "LLM", "MLOps"]
MAX_PAGES = 15
_HYD = re.compile(r"__staticRouterHydrationData = JSON\.parse\((\".*?\")\);", re.S)


def hydration(html: str) -> dict:
    m = _HYD.search(html)
    return json.loads(json.loads(m.group(1))).get("loaderData", {}) if m else {}


async def _page(http, url: str) -> dict:
    resp = await http.request("GET", url, headers={"Accept": "text/html"})
    return hydration(resp.text)


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    hits: dict[str, dict] = {}
    async def one(q: str):
        dry = 0
        for page in range(1, MAX_PAGES + 1):
            params = {"search": q, "sort": "relevance", "location": "united-states-USA", "page": page}
            s = (await _page(http, f"{BASE}/search?{urlencode(params)}")).get("search") or {}
            rows = s.get("searchResults") or []
            matched = 0   # count matches even if another query already took them, so queries stop alike
            for r in rows:
                pid = r.get("positionId") or r.get("id")
                if pid and (not title_ok or title_ok(r.get("postingTitle") or "")):
                    matched += 1
                    hits.setdefault(pid, r)
            dry = 0 if matched else dry + 1
            if not rows or dry >= 2:
                break

    await asyncio.gather(*(one(q) for q in QUERIES))

    async def detail(pid: str, r: dict) -> Job | None:
        url = f"{BASE}/details/{r.get('reqId') or r.get('id')}/{r.get('transformedPostingTitle', '')}"
        d = ((await _page(http, url)).get("jobDetails") or {}).get("jobsData") or {}
        locs = [", ".join(x for x in [l.get("city") or l.get("name"), l.get("stateProvince"), l.get("countryName")] if x)
                for l in (d.get("locations") or r.get("locations") or [])]
        desc = "\n\n".join(f"{h}\n{d[k]}" for h, k in [
            ("Summary", "jobSummary"), ("Description", "description"), ("Responsibilities", "responsibilities"),
            ("Minimum qualifications", "minimumQualifications"),
            ("Preferred qualifications", "preferredQualifications")] if d.get(k))
        return Job(
            source="apple", source_id=str(pid), company="Apple",
            title=(d.get("postingTitle") or r.get("postingTitle") or "").strip(), apply_url=url, job_url=url,
            location=locs[0] if locs else "", locations=locs, country="US",
            workplace="remote" if str(d.get("homeOffice") or r.get("homeOffice")) == "True" else "",
            employment_type=d.get("employmentType") or "",
            department=", ".join(d.get("teamNames") or []),
            posted_at=d.get("postDateInGMT") or r.get("postDateInGMT") or "", description=desc,
        )

    results = await asyncio.gather(*(detail(k, v) for k, v in hits.items()), return_exceptions=True)
    return [r for r in results if isinstance(r, Job)]
