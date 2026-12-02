"""Greenhouse job board API: one request returns every job with its description."""
from __future__ import annotations

from ..models import Company, Job
from ..text import html_to_text

API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    data = await http.get_json(API.format(slug=c.slug))
    jobs = []
    for j in (data or {}).get("jobs", []):
        title = (j.get("title") or "").strip()
        if title_ok and not title_ok(title):
            continue
        loc = ((j.get("location") or {}).get("name") or "").strip()
        offices = [o.get("location") or o.get("name") or "" for o in j.get("offices") or []]
        workplace = ""
        for m in j.get("metadata") or []:
            if (m.get("name") or "").lower() in {"location type", "workplace type", "remote"}:
                workplace = str(m.get("value") or "")
        url = j.get("absolute_url") or ""
        jobs.append(Job(
            source="greenhouse", source_id=str(j.get("id")), company=j.get("company_name") or c.name,
            title=title, apply_url=url, job_url=url, location=loc,
            locations=[x for x in [loc, *offices] if x],
            workplace=workplace, department=", ".join(d.get("name", "") for d in j.get("departments") or []),
            posted_at=j.get("first_published") or "", updated_at=j.get("updated_at") or "",
            description=html_to_text(j.get("content"), unescape_first=True),
        ))
    return jobs
