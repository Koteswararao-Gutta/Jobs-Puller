"""Google careers. The results page embeds full job data (AF_initDataCallback 'ds:1'),
20 jobs per page with description and qualifications, so no detail calls are needed.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode

from ..models import Company, Job
from ..text import html_to_text

BASE = "https://www.google.com/about/careers/applications/jobs/results"
QUERIES = ["machine learning", "AI engineer", "generative AI", "LLM", "AI agents"]
PAGE = 20
MAX_PAGES = 25
_DS1 = re.compile(r"AF_initDataCallback\(\{key: 'ds:1', hash: '[^']*', data:(.*?), sideChannel: \{\}\}\);", re.S)


def _get(lst, i, default=None):
    try:
        v = lst[i]
        return default if v is None else v
    except (IndexError, TypeError):
        return default


def _html(field) -> str:
    return html_to_text(_get(field, 1, "")) if isinstance(field, list) else ""


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def parse_page(html: str) -> tuple[list[list], int]:
    m = _DS1.search(html)
    if not m:
        return [], 0
    data = json.loads(m.group(1))
    return _get(data, 0, []), int(_get(data, 2, 0) or 0)


def to_job(r: list) -> Job:
    jid, title = str(_get(r, 0, "")), (_get(r, 1, "") or "").strip()
    locs = [_get(x, 0, "") for x in _get(r, 9, [])]
    countries = {_get(x, 5, "") for x in _get(r, 9, [])}
    ts = _get(_get(r, 12, []), 0)
    url = f"{BASE}/{jid}-{_slug(title)}"
    desc = "\n\n".join(x for x in [
        _html(_get(r, 10)), "Responsibilities\n" + _html(_get(r, 3)), "Qualifications\n" + _html(_get(r, 4)),
    ] if x.strip())
    return Job(
        source="google", source_id=jid, company=_get(r, 7, "") or "Google", title=title,
        apply_url=_get(r, 2, "") or url, job_url=url, location=locs[0] if locs else "", locations=locs,
        country="US" if "US" in countries else "",
        posted_at=datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else "",
        description=desc,
    )


async def fetch(http, c: Company, title_ok=None) -> list[Job]:
    seen: dict[str, Job] = {}
    async def one(q: str):
        for page in range(1, MAX_PAGES + 1):
            params = {"q": q, "location": "United States", "sort_by": "date", "page": page}
            resp = await http.request("GET", f"{BASE}?{urlencode(params)}", headers={"Accept": "text/html"})
            rows, total = parse_page(resp.text)
            for r in rows:
                jid = str(_get(r, 0, ""))
                if jid and jid not in seen and (not title_ok or title_ok(_get(r, 1, "") or "")):
                    seen[jid] = to_job(r)
            if len(rows) < PAGE or page * PAGE >= total:
                break

    await asyncio.gather(*(one(q) for q in QUERIES))
    return list(seen.values())
