"""Lever postings API: one request returns every posting with its description."""
from __future__ import annotations

from datetime import datetime, timezone

from ..models import Company, Job
from ..text import html_to_text

API = {"global": "https://api.lever.co/v0/postings/{slug}?mode=json",
       "eu": "https://api.eu.lever.co/v0/postings/{slug}?mode=json"}


def _ms(v) -> str:
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError):
        return ""


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    url = API["eu" if c.host == "eu" else "global"].format(slug=c.slug)
    data = await http.get_json(url) or []
    jobs = []
    for p in data:
        title = (p.get("text") or "").strip()
        if title_ok and not title_ok(title):
            continue
        cat = p.get("categories") or {}
        parts = [p.get("descriptionPlain") or ""]
        for lst in p.get("lists") or []:
            parts.append(f"{lst.get('text', '')}\n{html_to_text(lst.get('content'))}")
        parts.append(p.get("additionalPlain") or "")
        sal = p.get("salaryRange") or {}
        jobs.append(Job(
            source="lever", source_id=p.get("id", ""), company=c.name, title=title,
            apply_url=p.get("applyUrl") or p.get("hostedUrl") or "", job_url=p.get("hostedUrl") or "",
            location=cat.get("location") or "", locations=cat.get("allLocations") or [],
            country=(p.get("country") or "").upper(), workplace=p.get("workplaceType") or "",
            employment_type=cat.get("commitment") or "", department=cat.get("team") or "",
            posted_at=_ms(p.get("createdAt")),
            salary_min=sal.get("min"), salary_max=sal.get("max"), salary_currency=sal.get("currency") or "",
            description="\n\n".join(x.strip() for x in parts if x and x.strip()),
        ))
    return jobs
