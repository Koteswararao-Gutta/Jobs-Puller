"""Find which ATS a company uses by probing slug guesses on the public APIs.

    python -m jobs_puller discover names.txt --out config/discovered.yaml

Each line of names.txt is a company name, optionally `Name | slug1, slug2` to
add guesses. Greenhouse, Lever, Ashby and SmartRecruiters are probed; the board
with the most open jobs wins.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import yaml

from .http import FetchError, Http

PROBES = {
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{s}/jobs", lambda d: len(d.get("jobs", []))),
    "lever": ("https://api.lever.co/v0/postings/{s}?mode=json&limit=500", lambda d: len(d) if isinstance(d, list) else 0),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{s}", lambda d: len(d.get("jobs", []))),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=1",
                        lambda d: int(d.get("totalFound", 0))),
}
_SUFFIX = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|technologies|technology|labs?|group|holdings|"
                     r"incorporated|limited|plc|usa|us|the)\b\.?", re.I)

_GENERIC = re.compile(r"\b(services|service|systems|software|solutions|networks|consulting|resources|shared|"
                      r"platforms|digital|global|international|com|development|center|opco)\b", re.I)


def slug_guesses(name: str) -> list[str]:
    """Most specific first. The first guess that has jobs on any ATS wins."""
    base = name.lower().replace("&", "and")
    core = _SUFFIX.sub(" ", base)
    out = []
    generic = _GENERIC.sub(" ", core)
    for s in (base, core, generic):
        words = re.findall(r"[a-z0-9]+", s)
        if not words:
            continue
        out += ["".join(words), "-".join(words)]
        if words[-1] == "ai" and len(words) > 1:
            out.append("".join(words[:-1]))
    cw = re.findall(r"[a-z0-9]+", generic)
    if cw and not cw[-1].endswith("ai"):
        out.append("".join(cw) + "ai")
    return list(dict.fromkeys(x for x in out if len(x) > 1))


async def _probe(http: Http, ats: str, slug: str) -> int:
    url, count = PROBES[ats]
    try:
        d = await http.get_json(url.format(s=slug), allow_404=True)
    except FetchError:
        return 0
    try:
        return count(d) if d else 0
    except Exception:  # noqa: BLE001
        return 0


async def discover_one(http: Http, name: str, extra: list[str]) -> dict | None:
    guesses = list(dict.fromkeys(extra + slug_guesses(name)))
    for s in guesses:
        counts = await asyncio.gather(*(_probe(http, ats, s) for ats in PROBES))
        hits = [(n, ats) for n, ats in zip(counts, PROBES) if n]
        if hits:
            n, ats = max(hits)
            return {"name": name, "ats": ats, "slug": s, "open_jobs": n}
    return None


async def _discover(lines: list[str], concurrency: int):
    sem = asyncio.Semaphore(concurrency)
    async with Http(per_host=12, retries=1, timeout=20) as http:
        async def one(line):
            name, _, extra = line.partition("|")
            async with sem:
                return name.strip(), await discover_one(http, name.strip(),
                                                        [x.strip() for x in extra.split(",") if x.strip()])
        return await asyncio.gather(*(one(x) for x in lines))


def discover(names_file: str, out: str, concurrency: int = 16) -> tuple[list[dict], list[str]]:
    lines = [x.strip() for x in Path(names_file).read_text().splitlines() if x.strip() and not x.startswith("#")]
    res = asyncio.run(_discover(lines, concurrency))
    found = [r for _, r in res if r]
    missing = [n for n, r in res if not r]
    Path(out).write_text(yaml.safe_dump(found, sort_keys=False, allow_unicode=True))
    return found, missing
