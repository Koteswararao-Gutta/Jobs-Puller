"""SmartRecruiters public postings API. Details fetched only for matching titles."""
from __future__ import annotations

import asyncio

from ..models import Company, Job
from ..text import html_to_text

API = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"
PAGE = 100
MAX_PAGES = 20


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    hits = []
    for page in range(MAX_PAGES):
        data = await http.get_json(f"{API.format(slug=c.slug)}?limit={PAGE}&offset={page * PAGE}") or {}
        content = data.get("content") or []
        hits += [p for p in content if not title_ok or title_ok(p.get("name") or "")]
        if len(content) < PAGE:
            break

    async def detail(p: dict) -> Job | None:
        d = await http.get_json(f"{API.format(slug=c.slug)}/{p['id']}") or {}
        loc = d.get("location") or p.get("location") or {}
        secs = ((d.get("jobAd") or {}).get("sections") or {})
        desc = "\n\n".join(html_to_text((secs.get(k) or {}).get("text"))
                           for k in ("jobDescription", "qualifications", "additionalInformation"))
        url = d.get("postingUrl") or f"https://jobs.smartrecruiters.com/{c.slug}/{p['id']}"
        return Job(
            source="smartrecruiters", source_id=str(p["id"]), company=c.name, title=(p.get("name") or "").strip(),
            apply_url=d.get("applyUrl") or url, job_url=url,
            location=", ".join(x for x in [loc.get("city"), loc.get("region"), loc.get("country")] if x),
            country=(loc.get("country") or "").upper(), workplace="remote" if loc.get("remote") else "",
            employment_type=((p.get("typeOfEmployment") or {}).get("label") or ""),
            posted_at=p.get("releasedDate") or "", description=desc.strip(),
        )

    results = await asyncio.gather(*(detail(p) for p in hits), return_exceptions=True)
    return [r for r in results if isinstance(r, Job)]
