"""Workday career sites (the JSON the careers page itself calls).

List calls are cheap (20 per page). Descriptions need one call per job, so we
only fetch details for titles that pass `title_ok`.
"""
from __future__ import annotations

import asyncio
import logging

from ..models import Company, Job
from ..text import html_to_text

log = logging.getLogger(__name__)
QUERIES = ["machine learning", "AI engineer", "artificial intelligence", "generative AI", "LLM", "MLOps"]
PAGE = 20
MAX_PAGES = 10


HOSTS = (5, 1, 12, 3, 10, 103, 108, 501)
_resolved: dict[str, str] = {}


async def _resolve(http, c: Company) -> str:
    """Use c.host if given, else find the right wdN host (logged in health.json via the error text)."""
    if c.host:
        return c.host
    if c.key in _resolved:
        return _resolved[c.key]
    for n in HOSTS:
        host = f"{c.slug}.wd{n}.myworkdayjobs.com"
        try:
            d = await http.post_json(f"https://{host}/wday/cxs/{c.slug}/{c.site}/jobs",
                                     {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""}, allow_404=True, retries=0)
        except Exception:  # noqa: BLE001 - wrong host answers 4xx or does not resolve
            continue
        if d and "jobPostings" in d:
            _resolved[c.key] = host
            log.info("workday host for %s is %s (add it to config/workday.yaml)", c.name, host)
            return host
    raise LookupError(f"no workday host found for {c.slug}/{c.site}")


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    host = await _resolve(http, c)
    c = Company(**{**c.__dict__, "host": host})
    base = f"https://{c.host}/wday/cxs/{c.slug}/{c.site}"
    paths: dict[str, dict] = {}
    for q in QUERIES:
        for page in range(MAX_PAGES):
            body = {"appliedFacets": {}, "limit": PAGE, "offset": page * PAGE, "searchText": q}
            data = await http.post_json(f"{base}/jobs", body) or {}
            posts = data.get("jobPostings") or []
            for p in posts:
                path = p.get("externalPath")
                if path and path not in paths and (not title_ok or title_ok(p.get("title") or "")):
                    paths[path] = p
            if len(posts) < PAGE:
                break

    async def detail(path: str, p: dict) -> Job | None:
        d = (await http.get_json(f"{base}{path}") or {}).get("jobPostingInfo") or {}
        if not d:
            return None
        locs = [d.get("location") or p.get("locationsText") or ""] + list(d.get("additionalLocations") or [])
        ext = d.get("externalUrl") or f"https://{c.host}/en-US/{c.site}{path}"
        return Job(
            source="workday", source_id=d.get("jobReqId") or d.get("id") or path, company=c.name,
            title=(d.get("title") or p.get("title") or "").strip(), apply_url=ext.rstrip("/") + "/apply",
            job_url=ext, location=locs[0], locations=[x for x in locs if x],
            country="US" if ((d.get("country") or {}).get("descriptor") or "") in {"United States of America", "United States"} else "",
            workplace=(d.get("remoteType") or "").lower(), employment_type=d.get("timeType") or "",
            posted_at=d.get("startDate") or "", description=html_to_text(d.get("jobDescription")),
        )

    results = await asyncio.gather(*(detail(k, v) for k, v in paths.items()), return_exceptions=True)
    return [r for r in results if isinstance(r, Job)]
