"""Score a job against config/profile.yaml. Pure functions, no I/O after load."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .locations import classify, is_remote
from .models import Job

_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|to|–)\s*\d{1,2}\s*)?\+?\s*years?", re.I)


def _kw_regex(kw: str) -> re.Pattern:
    prefix = kw.endswith("*")
    kw = kw.rstrip("*")
    tail = "" if prefix else r"(?![a-z0-9])"
    return re.compile(r"(?<![a-z0-9])" + re.escape(kw) + tail, re.I)


class Matcher:
    def __init__(self, path: str | Path = "config/profile.yaml"):
        cfg = yaml.safe_load(Path(path).read_text())
        self.cfg = cfg
        self.min_score = int(cfg.get("min_score", 40))
        self.years = int(cfg.get("years_experience", 5))
        t = cfg["titles"]
        comp = lambda xs: [re.compile(x, re.I) for x in xs]  # noqa: E731
        self.t_strong, self.t_good, self.t_weak, self.t_excl = (
            comp(t["strong"]), comp(t["good"]), comp(t["weak"]), comp(t["exclude"]))
        self.seniority = [(k, re.compile(v["pattern"], re.I), int(v["points"])) for k, v in cfg["seniority"].items()]
        s = cfg["skills"]
        self.skills_cap = int(s.get("skills_cap", 35))
        self.skills = [(k.rstrip("*"), _kw_regex(k), int(v)) for k, v in s["weights"].items()]
        d = cfg["domains"]
        self.domain_pts, self.domains = int(d["points"]), [_kw_regex(k) for k in d["keywords"]]
        sp = cfg["sponsorship"]
        self.sp_block, self.sp_ok = comp(sp["blocked"]), comp(sp["ok"])
        self.clouds = {k: re.compile(v, re.I) for k, v in cfg["clouds"].items()}

    # ---- title gate (cheap, used by adapters before detail calls) ----
    def title_tier(self, title: str) -> str | None:
        t = " ".join(title.split())
        if any(p.search(t) for p in self.t_excl):
            return None
        for name, pats in (("strong", self.t_strong), ("good", self.t_good), ("weak", self.t_weak)):
            if any(p.search(t) for p in pats):
                return name
        return None

    def title_ok(self, title: str) -> bool:
        return self.title_tier(title) is not None

    # ---- full scoring ----
    def sponsorship(self, text: str) -> tuple[str, str]:
        flat = " ".join(text.split())
        for p in self.sp_block:
            m = p.search(flat)
            if m:
                return "blocked", _snip(flat, m)
        for p in self.sp_ok:
            m = p.search(flat)
            if m:
                return "ok", _snip(flat, m)
        return "unknown", ""

    def min_years(self, text: str) -> int | None:
        vals = []
        for m in _YEARS.finditer(text):
            window = text[m.end(): m.end() + 60].lower()
            if "experience" in window or "exp" in window[:15]:
                n = int(m.group(1))
                if 0 < n <= 20:
                    vals.append(n)
        return max(vals) if vals else None

    def score(self, job: Job) -> Job | None:
        """Fill score fields. Returns None if the job is out (bad title or outside the US)."""
        tier = self.title_tier(job.title)
        if tier is None:
            return None
        region = classify(job.country, job.locations or [job.location])
        if region == "non_us":
            return None
        pts, why = {"strong": 50, "good": 35, "weak": 15}[tier], [f"title:{tier}"]
        if region == "us":
            job.country = "US"
            pts += 5
            why.append("us")
        if is_remote(job.workplace, job.locations or [job.location]):
            if not job.workplace:
                job.workplace = "remote"
            pts += 3
            why.append("remote")

        for name, pat, p in self.seniority:
            if pat.search(job.title):
                job.seniority = name
                pts += p
                why.append(f"level:{name}")
                break
        else:
            job.seniority = "mid"

        text = f"{job.title}\n{job.description}"
        hits, sk = [], 0
        for name, pat, p in self.skills:
            if pat.search(text):
                hits.append(name)
                sk += p
        sk = min(sk, self.skills_cap)
        pts += sk
        if hits:
            why.append(f"skills:{sk}:" + ",".join(hits[:12]))

        if any(p.search(text) for p in self.domains):
            pts += self.domain_pts
            why.append("domain")

        job.min_years = self.min_years(job.description)
        if job.min_years is not None and job.min_years > self.years + 2:
            pen = 15 if job.min_years >= self.years + 5 else 8
            pts -= pen
            why.append(f"years:{job.min_years}:-{pen}")

        job.sponsorship, job.sponsorship_evidence = self.sponsorship(job.description)
        if job.sponsorship == "blocked":
            pts -= 30
            why.append("sponsorship:blocked")
        elif job.sponsorship == "ok":
            pts += 5
            why.append("sponsorship:ok")

        if job.company_tier == 1:
            pts += 5
            why.append("company:tier1")
        if (job.h1b or {}).get("lca_count", 0) >= 100:
            pts += 5
            why.append("h1b:strong")

        age = _age_days(job.posted_at)
        if age is not None and age <= 7:
            pts += 3
            why.append("fresh")
        elif age is not None and age > 180:
            pts -= 10
            why.append("stale:180d")
        elif age is not None and age > 90:
            pts -= 5
            why.append("stale:90d")

        job.clouds = [k for k, p in self.clouds.items() if p.search(text)]
        job.score, job.score_reasons = max(0, min(100, pts)), why
        return job


def _snip(s: str, m: re.Match, pad: int = 90) -> str:
    return s[max(0, m.start() - pad): m.end() + pad].strip()


def _age_days(iso: str) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 86400
