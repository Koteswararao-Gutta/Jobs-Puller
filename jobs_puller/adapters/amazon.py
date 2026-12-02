"""amazon.jobs search JSON. Amazon is not one board per slug, so we run a few searches."""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlencode

from ..models import Company, Job

API = "https://www.amazon.jobs/en/search.json"
QUERIES = ["AI engineer", "machine learning engineer", "generative AI", "LLM", "MLOps", "applied scientist",
           "software development engineer AI"]
PAGE = 100
MAX_PAGES = 5


def _date(s: str) -> str:
    try:
        return datetime.strptime(" ".join(s.split()), "%B %d, %Y").date().isoformat()
    except (ValueError, AttributeError):
        return ""


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    seen: dict[str, Job] = {}
    for q in QUERIES:
        for page in range(MAX_PAGES):
            params = {"base_query": q, "result_limit": PAGE, "offset": page * PAGE, "sort": "recent",
                      "normalized_country_code[]": "USA"}
            data = await http.get_json(f"{API}?{urlencode(params)}") or {}
            batch = data.get("jobs") or []
            for j in batch:
                jid = str(j.get("id_icims") or j.get("id"))
                title = (j.get("title") or "").strip()
                if jid in seen or (title_ok and not title_ok(title)):
                    continue
                desc = "\n\n".join(x for x in [
                    j.get("description") or "",
                    "Basic qualifications\n" + (j.get("basic_qualifications") or ""),
                    "Preferred qualifications\n" + (j.get("preferred_qualifications") or ""),
                ] if x.strip())
                seen[jid] = Job(
                    source="amazon", source_id=jid, company="Amazon", title=title,
                    apply_url=j.get("url_next_step") or f"https://www.amazon.jobs{j.get('job_path', '')}",
                    job_url=f"https://www.amazon.jobs{j.get('job_path', '')}",
                    location=j.get("normalized_location") or j.get("location") or "",
                    country="US" if j.get("country_code") == "USA" else (j.get("country_code") or ""),
                    employment_type=j.get("job_schedule_type") or "", department=j.get("job_category") or "",
                    posted_at=_date(j.get("posted_date") or ""), description=desc.replace("<br/>", "\n"),
                )
            if len(batch) < PAGE:
                break
    return list(seen.values())
