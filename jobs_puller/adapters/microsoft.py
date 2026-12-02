"""Microsoft careers (apply.careers.microsoft.com, the JSON its own search page calls).

Search returns 10 per page; details (with the description) are fetched only for
titles that pass `title_ok`.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from urllib.parse import urlencode

from ..models import Company, Job
from ..text import html_to_text

BASE = "https://apply.careers.microsoft.com/api/pcsx"
QUERIES = ["machine learning", "AI engineer", "generative AI", "LLM", "applied scientist", "MLOps", "agents"]
PAGE = 10
MAX_PAGES = 40


def _ts(v) -> str:
    try:
        return datetime.fromtimestamp(int(v), tz=timezone.utc).isoformat()
    except (TypeError, ValueError):
        return ""


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    hits: dict[str, dict] = {}
    async def one(q: str):
        for page in range(MAX_PAGES):
            params = {"domain": "microsoft.com", "query": q, "location": "United States",
                      "start": page * PAGE, "sort_by": "timestamp"}
            data = (await http.get_json(f"{BASE}/search?{urlencode(params)}") or {}).get("data") or {}
            posts = data.get("positions") or []
            for p in posts:
                pid = str(p.get("id"))
                if pid not in hits and (not title_ok or title_ok(p.get("name") or "")):
                    hits[pid] = p
            if len(posts) < PAGE or (page + 1) * PAGE >= int(data.get("count") or 0):
                break

    await asyncio.gather(*(one(q) for q in QUERIES))

    async def detail(pid: str, p: dict) -> Job | None:
        d = (await http.get_json(f"{BASE}/position_details?position_id={pid}&domain=microsoft.com&hl=en")
             or {}).get("data") or {}
        locs = d.get("standardizedLocations") or p.get("standardizedLocations") or []
        url = d.get("publicUrl") or f"https://apply.careers.microsoft.com/careers/job/{pid}"
        et = d.get("efcustomTextEmploymentType") or []
        return Job(
            source="microsoft", source_id=str(d.get("displayJobId") or pid), company="Microsoft",
            title=(d.get("name") or p.get("name") or "").strip(), apply_url=url, job_url=url,
            location=locs[0] if locs else "", locations=locs,
            country="US" if any(x.endswith(", US") or x == "United States" for x in locs) else "",
            workplace=(d.get("workLocationOption") or "").lower(), employment_type=et[0] if et else "",
            department=d.get("department") or "", posted_at=_ts(d.get("postedTs") or p.get("postedTs")),
            description=html_to_text(d.get("jobDescription")),
        )

    results = await asyncio.gather(*(detail(k, v) for k, v in hits.items()), return_exceptions=True)
    return [r for r in results if isinstance(r, Job)]
