"""The one job record every adapter produces."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field


@dataclass
class Company:
    name: str
    ats: str                      # greenhouse | lever | ashby | workday | amazon | smartrecruiters
    slug: str = ""                # board token / org slug / tenant
    host: str = ""                # workday only: e.g. nvidia.wd5.myworkdayjobs.com
    site: str = ""                # workday only: e.g. NVIDIAExternalCareerSite
    tier: int = 2                 # 1 = top AI / top sponsor, 2 = good, 3 = other
    h1b: dict = field(default_factory=dict)   # {"lca_fy": int, "lca_count": int, "median_wage": int}

    @property
    def key(self) -> str:
        return f"{self.ats}:{self.slug or self.name}".lower()


@dataclass
class Job:
    source: str                   # ats name, used for the per-source lists
    source_id: str                # id inside that ATS
    company: str
    title: str
    apply_url: str
    job_url: str = ""
    location: str = ""
    locations: list[str] = field(default_factory=list)
    country: str = ""             # best guess, "US" when known
    workplace: str = ""           # remote | hybrid | onsite | ""
    employment_type: str = ""     # full-time | contract | ...
    department: str = ""
    posted_at: str = ""           # ISO 8601 when the ATS gives it
    updated_at: str = ""
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str = ""
    description: str = ""         # plain text, full JD
    company_key: str = ""
    company_tier: int = 2
    h1b: dict = field(default_factory=dict)
    # filled by the matcher
    score: int = 0
    score_reasons: list[str] = field(default_factory=list)
    sponsorship: str = "unknown"  # ok | blocked | unknown
    sponsorship_evidence: str = ""
    clouds: list[str] = field(default_factory=list)
    min_years: int | None = None
    seniority: str = ""

    @property
    def job_id(self) -> str:
        raw = f"{self.source}|{self.company_key}|{self.source_id}"
        return hashlib.sha1(raw.encode()).hexdigest()[:16]

    @property
    def dup_key(self) -> str:
        """Same company + title + location. Big companies post many identical requisitions;
        the applier should apply once per dup_key."""
        norm = lambda s: " ".join((s or "").lower().split())  # noqa: E731
        raw = f"{norm(self.company)}|{norm(self.title)}|{norm(self.location)}"
        return hashlib.sha1(raw.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["job_id"] = self.job_id
        d["dup_key"] = self.dup_key
        return d


class Partial(list):
    """Adapter result where some per-job detail requests failed. The run updates these
    jobs but does not close the company's missing ones, since they may only have failed."""
    incomplete = True


def gathered(results: list) -> list:
    """Turn asyncio.gather(..., return_exceptions=True) output into a job list,
    marked Partial if anything failed."""
    jobs = [r for r in results if isinstance(r, Job)]
    if any(isinstance(r, BaseException) for r in results):
        out = Partial(jobs)
        out.failed = sum(isinstance(r, BaseException) for r in results)
        return out
    return jobs
