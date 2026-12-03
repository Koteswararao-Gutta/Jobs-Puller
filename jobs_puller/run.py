"""One pull: fetch every company, score, update the DB, write the feeds."""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import time
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .adapters import ADAPTERS
from .http import Http
from .matcher import Matcher
from .models import Company, Job
from .store import Store, now

log = logging.getLogger("jobs_puller")
SOURCES = ["greenhouse", "lever", "ashby", "workday", "smartrecruiters", "amazon", "google", "microsoft", "apple", "oracle_hcm"]
# Seconds one company may take. Big-tech sites need many paged requests.
TIMEOUTS = {"oracle_hcm": 900, "apple": 1200, "microsoft": 900, "google": 900, "amazon": 600, "workday": 600}
LIGHT = ["job_id", "seq", "score", "title", "company", "location", "workplace", "country", "apply_url",
         "posted_at", "first_seen", "sponsorship", "seniority", "min_years", "clouds", "salary_min", "salary_max",
         "employment_type"]


def load_companies(paths: str) -> list[Company]:
    """`paths` is a comma separated list of YAML files; missing files are skipped."""
    raw = []
    for p in str(paths).split(","):
        if p.strip() and Path(p.strip()).exists():
            raw += yaml.safe_load(Path(p.strip()).read_text()) or []
    out, seen = [], set()
    for r in raw:
        c = Company(**{k: v for k, v in r.items() if k in Company.__dataclass_fields__})
        if c.ats in ADAPTERS and c.key not in seen:
            seen.add(c.key)
            out.append(c)
    return out


async def _pull_one(http: Http, c: Company, m: Matcher, sem: asyncio.Semaphore):
    async with sem:
        t0 = time.monotonic()
        try:
            raw = await asyncio.wait_for(ADAPTERS[c.ats](http, c, m.title_ok), timeout=TIMEOUTS.get(c.ats, 300))
        except Exception as e:  # noqa: BLE001 - one company must never break the run
            return c, None, f"{type(e).__name__}: {e}", time.monotonic() - t0
        return c, raw, None, time.monotonic() - t0


async def pull(companies: list[Company], m: Matcher, concurrency: int = 48):
    sem = asyncio.Semaphore(concurrency)
    async with Http() as http:
        res = await asyncio.gather(*(_pull_one(http, c, m, sem) for c in companies))
        return res, dict(http.stats)


def run(companies_path="config/companies.yaml", profile_path="config/profile.yaml", out="data",
        only: str | None = None, limit: int | None = None) -> dict:
    started, t0 = now(), time.monotonic()
    m = Matcher(profile_path)
    companies = load_companies(companies_path)
    if only:
        companies = [c for c in companies if c.ats in only.split(",") or c.name.lower() in only.lower().split(",")]
    if limit:
        companies = companies[:limit]
    log.info("pulling %d companies", len(companies))
    results, http_stats = asyncio.run(pull(companies, m))

    out = Path(out)
    store = Store(out / "jobs.db")
    ts = now()
    new_ids, reopened_ids, closed_ids, errors = [], [], [], []
    per_source = Counter()
    for c, raw, err, secs in results:
        if err is not None:
            errors.append({"company": c.name, "ats": c.ats, "error": err})
            store.company_result(c.key, c.name, c.ats, ts, None, None, err)
            continue
        prev_open = store.db.execute("SELECT COUNT(*) FROM jobs WHERE company_key=? AND status='open'",
                                     (c.key,)).fetchone()[0]
        if not raw and prev_open >= 5:
            err = f"board returned 0 jobs but {prev_open} were open last run; not closing them"
            errors.append({"company": c.name, "ats": c.ats, "error": err})
            store.company_result(c.key, c.name, c.ats, ts, 0, 0, err)
            continue
        matched: dict[str, Job] = {}
        for j in raw:
            j.company_key, j.company_tier, j.h1b = c.key, c.tier, c.h1b
            if m.score(j) and j.score >= m.min_score:
                matched[j.job_id] = j
        n, r = store.upsert(list(matched.values()), ts)
        new_ids += n
        reopened_ids += r
        if getattr(raw, "incomplete", False):
            errors.append({"company": c.name, "ats": c.ats,
                           "error": f"{raw.failed} job detail requests failed; skipped closing missing jobs"})
        else:
            closed_ids += store.close_missing(c.key, set(matched), ts)
        store.company_result(c.key, c.name, c.ats, ts, len(raw), len(matched), None)
        per_source[c.ats] += len(matched)
    store.prune()

    stats = {
        "started": started, "seconds": round(time.monotonic() - t0, 1), "companies": len(companies),
        "companies_failed": len(errors), "matched_this_run": sum(per_source.values()),
        "new": len(new_ids), "reopened": len(reopened_ids), "closed": len(closed_ids),
        "by_source": dict(per_source), "http": http_stats,
    }
    store.log_run(started, stats)
    store.db.commit()
    _export(store, out, new_ids + reopened_ids, closed_ids, errors, stats)
    store.close()
    log.info("done: %s", json.dumps({k: v for k, v in stats.items() if k != "http"}))
    return stats


def _export(store: Store, out: Path, fresh: list[str], closed: list[str], errors: list[dict], stats: dict):
    feed = out / "feed"
    (out / "by_source").mkdir(parents=True, exist_ok=True)
    feed.mkdir(parents=True, exist_ok=True)
    open_rows = store.rows("status='open'")
    by_src = defaultdict(list)
    for r in open_rows:
        by_src[r["source"]].append({k: r.get(k) for k in LIGHT})
    for s in SOURCES:
        _dump(out / "by_source" / f"{s}.json", by_src.get(s, []))
    with gzip.open(feed / "open.jsonl.gz", "wt", encoding="utf-8") as f:
        for r in open_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    fresh_set = set(fresh)
    _dump(feed / "new.json", [r for r in open_rows if r["job_id"] in fresh_set])
    _dump(feed / "closed.json", closed)
    _dump(out / "health.json", {**stats, "errors": errors})
    _summary(out / "README.md", open_rows, stats, errors)


def _dump(path: Path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)


def _summary(path: Path, rows: list[dict], stats: dict, errors: list[dict]):
    ready = [r for r in rows if r["sponsorship"] != "blocked"]
    lines = [
        "# Jobs-Puller summary", "",
        f"Last run: {stats['started']} ({stats['seconds']}s, {stats['companies']} companies, "
        f"{stats['companies_failed']} failed)", "",
        f"Open matching jobs: **{len(rows)}** ({len(ready)} without a sponsorship blocker). "
        f"This run: {stats['new']} new, {stats['reopened']} reopened, {stats['closed']} closed.", "",
        "| Source | Open jobs |", "|---|---|",
        *[f"| {s} | {sum(1 for r in rows if r['source'] == s)} |" for s in SOURCES], "",
        "## Top 100 open jobs (no sponsorship blocker)", "",
        "| Score | Company | Title | Location | Sponsorship | First seen |", "|---|---|---|---|---|---|",
    ]
    for r in ready[:100]:
        title = r["title"].replace("|", "/")
        loc = (r["location"] or "").replace("|", "/")[:40]
        lines.append(f"| {r['score']} | {r['company']} | [{title}]({r['apply_url']}) | {loc} | "
                     f"{r['sponsorship']} | {r['first_seen'][:10]} |")
    if errors:
        lines += ["", f"## Failed companies ({len(errors)})", ""]
        lines += [f"- {e['company']} ({e['ats']}): {e['error'][:140]}" for e in errors[:100]]
    path.write_text("\n".join(lines) + "\n")
