"""Oracle Recruiting Cloud (Oracle HCM candidate experience), used by JPMorgan, Oracle and others.

Company config: host = tenant host (e.g. jpmc.fa.oraclecloud.com), site = site number (e.g. CX_1001).
Keyword searches are paged; full descriptions are fetched only for US jobs whose title matches.
"""
from __future__ import annotations

import asyncio
from urllib.parse import quote

from ..models import Company, Job
from ..text import html_to_text

QUERIES = ["machine learning", "artificial intelligence", "AI engineer", "generative AI", "LLM", "MLOps"]
PAGE = 25
MAX_PAGES = 20


def _is_us(r: dict) -> bool:
    if r.get("PrimaryLocationCountry") == "US":
        return True
    return any((s.get("CountryCode") or "") == "US" for s in r.get("secondaryLocations") or [])


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    api = f"https://{c.host}/hcmRestApi/resources/latest"
    hits: dict[str, dict] = {}

    async def one(q: str):
        for page in range(MAX_PAGES):
            finder = (f"findReqs;siteNumber={c.site},facetsList=NONE,limit={PAGE},offset={page * PAGE},"
                      f"keyword={quote(chr(34) + q + chr(34))},sortBy=POSTING_DATES_DESC")
            data = await http.get_json(f"{api}/recruitingCEJobRequisitions?onlyData=true"
                                       f"&expand=requisitionList.secondaryLocations&finder={finder}") or {}
            item = (data.get("items") or [{}])[0]
            rows = item.get("requisitionList") or []
            for r in rows:
                rid = str(r.get("Id"))
                if rid not in hits and _is_us(r) and (not title_ok or title_ok(r.get("Title") or "")):
                    hits[rid] = r
            if len(rows) < PAGE or (page + 1) * PAGE >= int(item.get("TotalJobsCount") or 0):
                break

    await asyncio.gather(*(one(q) for q in QUERIES))

    async def detail(rid: str, r: dict) -> Job | None:
        finder = f'ById;Id="{rid}",siteNumber={c.site}'
        d = ((await http.get_json(f"{api}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
                                  f"&finder={quote(finder, safe=';,=')}") or {}).get("items") or [{}])[0]
        locs = [r.get("PrimaryLocation") or ""] + [s.get("Name") or "" for s in r.get("secondaryLocations") or []]
        desc = "\n\n".join(html_to_text(d.get(k) or r.get(k)) for k in (
            "ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr", "ShortDescriptionStr")
            if d.get(k) or r.get(k))
        url = f"https://{c.host}/hcmUI/CandidateExperience/en/sites/{c.site}/job/{rid}"
        return Job(
            source="oracle_hcm", source_id=rid, company=c.name, title=(r.get("Title") or "").strip(),
            apply_url=url, job_url=url, location=locs[0], locations=[x for x in locs if x], country="US",
            workplace=(r.get("WorkplaceType") or "").lower(), employment_type=r.get("JobSchedule") or "",
            department=r.get("JobFamily") or "", posted_at=r.get("PostedDate") or "", description=desc,
        )

    results = await asyncio.gather(*(detail(k, v) for k, v in hits.items()), return_exceptions=True)
    return [x for x in results if isinstance(x, Job)]
