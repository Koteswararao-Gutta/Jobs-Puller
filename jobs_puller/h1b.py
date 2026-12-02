"""Rank H-1B sponsors from DOL LCA disclosure files.

    python -m jobs_puller h1b LCA_Disclosure_Data_FY2026_Q*.xlsx --out config/h1b_employers.csv

Keeps certified H-1B filings in computer and math jobs (SOC 15-xxxx), groups by
employer, and records:
  tech_lcas      certified tech LCAs in the files given
  ai_lcas        those whose job title is AI / ML / data science
  transfer_lcas  filings marked CHANGE_EMPLOYER (H-1B transfers in)
  median_wage    median annual offered wage
  h1b_dependent  employer declared H-1B dependent (typical of staffing firms)
The score favours many filings, AI titles, transfers and higher pay.
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

_SUFFIX = re.compile(
    r"\b(INC|INCORPORATED|LLC|L\.L\.C|LLP|LTD|LIMITED|CORP|CORPORATION|CO|COMPANY|PLC|PC|LP|NA|N\.A|USA|US|"
    r"AMERICA|AMERICAS|NORTH AMERICA|HOLDINGS|GROUP|THE|DBA)\b\.?")
_AI = re.compile(r"\b(AI|A\.I\.|ML|MACHINE LEARNING|ARTIFICIAL INTELLIGENCE|DATA SCIEN\w*|LLM|GEN ?AI|GENERATIVE|"
                 r"DEEP LEARNING|NLP|COMPUTER VISION|APPLIED SCIENTIST|MLOPS)\b")
_UNIT = {"Year": 1, "Month": 12, "Bi-Weekly": 26, "Week": 52, "Hour": 2080}


def norm(name: str) -> str:
    s = re.sub(r"[^A-Z0-9& ]", " ", (name or "").upper().replace(",", " ").replace(".", " "))
    s = _SUFFIX.sub(" ", s)
    return " ".join(s.split())


def _rows(path: str):
    from python_calamine import CalamineWorkbook
    rows = CalamineWorkbook.from_path(path).get_sheet_by_index(0).iter_rows()
    head = next(rows)
    idx = {h: i for i, h in enumerate(head)}
    for r in rows:
        yield lambda k, r=r: r[idx[k]] if k in idx else None


def build(paths: list[str], out: str, top: int = 5000) -> int:
    agg = defaultdict(lambda: {"names": defaultdict(int), "tech": 0, "ai": 0, "transfer": 0, "wages": [],
                               "dependent": 0, "states": defaultdict(int)})
    for p in paths:
        for g in _rows(p):
            if g("VISA_CLASS") != "H-1B" or not str(g("CASE_STATUS") or "").startswith("Certified"):
                continue
            if not str(g("SOC_CODE") or "").startswith("15-"):
                continue
            name = str(g("EMPLOYER_NAME") or "").strip()
            key = norm(name)
            if not key:
                continue
            a = agg[key]
            a["names"][name] += 1
            a["tech"] += 1
            if _AI.search(str(g("JOB_TITLE") or "").upper()):
                a["ai"] += 1
            try:
                if float(g("CHANGE_EMPLOYER") or 0) > 0:
                    a["transfer"] += 1
            except (TypeError, ValueError):
                pass
            try:
                w = float(g("WAGE_RATE_OF_PAY_FROM") or 0) * _UNIT.get(g("WAGE_UNIT_OF_PAY"), 0)
                if 30_000 < w < 1_000_000:
                    a["wages"].append(w)
            except (TypeError, ValueError):
                pass
            if g("H_1B_DEPENDENT") == "Yes":
                a["dependent"] += 1
            a["states"][g("WORKSITE_STATE") or ""] += 1

    rows = []
    for key, a in agg.items():
        if a["tech"] < 5:
            continue
        med = int(median(a["wages"])) if a["wages"] else 0
        dep = a["dependent"] > a["tech"] / 2
        score = (math.log10(a["tech"]) * 30 + min(a["ai"] / a["tech"], 0.5) * 60 + math.log10(1 + a["ai"]) * 10
                 + min(a["transfer"] / a["tech"], 0.6) * 20 + max(0, (med - 90_000) / 10_000) * 2
                 - (15 if dep else 0))
        rows.append({
            "key": key, "name": max(a["names"], key=a["names"].get), "tech_lcas": a["tech"], "ai_lcas": a["ai"],
            "transfer_lcas": a["transfer"], "median_wage": med, "h1b_dependent": "yes" if dep else "no",
            "top_state": max(a["states"], key=a["states"].get), "score": round(score, 1),
        })
    rows.sort(key=lambda r: -r["score"])
    rows = rows[:top]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return len(rows)
