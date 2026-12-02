"""Ashby posting API: one request returns every listed job with description and pay."""
from __future__ import annotations

from ..models import Company, Job

API = "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
_COUNTRY = {"united states": "US", "usa": "US", "us": "US", "united states of america": "US"}


def _country(addr: dict | None) -> str:
    c = (((addr or {}).get("postalAddress") or {}).get("addressCountry") or "").strip()
    return _COUNTRY.get(c.lower(), c)


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    data = await http.get_json(API.format(slug=c.slug)) or {}
    jobs = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        title = (j.get("title") or "").strip()
        if title_ok and not title_ok(title):
            continue
        sec = j.get("secondaryLocations") or []
        locs = [j.get("location") or ""] + [s.get("location") or "" for s in sec]
        countries = {_country(j.get("address"))} | {_country(s.get("address")) for s in sec}
        countries.discard("")
        smin = smax = None
        cur = ""
        for comp in ((j.get("compensation") or {}).get("summaryComponents") or []):
            if comp.get("compensationType") == "Salary":
                smin, smax, cur = comp.get("minValue"), comp.get("maxValue"), comp.get("currencyCode") or ""
                break
        wp = (j.get("workplaceType") or "").lower()
        if not wp and j.get("isRemote"):
            wp = "remote"
        jobs.append(Job(
            source="ashby", source_id=j.get("id", ""), company=c.name, title=title,
            apply_url=j.get("applyUrl") or j.get("jobUrl") or "", job_url=j.get("jobUrl") or "",
            location=locs[0], locations=[x for x in locs if x],
            country="US" if "US" in countries else (next(iter(countries)) if countries else ""),
            workplace=wp, employment_type=j.get("employmentType") or "",
            department=j.get("department") or "", posted_at=j.get("publishedAt") or "",
            salary_min=int(smin) if smin else None, salary_max=int(smax) if smax else None, salary_currency=cur,
            description=j.get("descriptionPlain") or "",
        ))
    return jobs
