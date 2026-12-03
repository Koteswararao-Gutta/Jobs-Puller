"""SQLite state: what we have seen, when, and whether it is still open.

The applier contract lives here:
  * `job_id` is stable across runs (hash of source, company, ATS id).
  * `seq` increases every time a job is first seen. An applier keeps the last
    `seq` it processed and asks for `seq > cursor`. No timestamps, no races.
  * `status` is `open` or `closed`. A job closes only when its company was
    fetched successfully and the job was missing, so an outage never closes jobs.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY,
  dup_key TEXT,
  seq INTEGER NOT NULL,
  source TEXT NOT NULL, source_id TEXT NOT NULL, company_key TEXT NOT NULL,
  company TEXT, title TEXT, apply_url TEXT, job_url TEXT,
  location TEXT, locations TEXT, country TEXT, workplace TEXT, employment_type TEXT, department TEXT,
  posted_at TEXT, updated_at TEXT,
  salary_min INTEGER, salary_max INTEGER, salary_currency TEXT,
  description TEXT,
  company_tier INTEGER, h1b TEXT,
  score INTEGER, score_reasons TEXT, sponsorship TEXT, sponsorship_evidence TEXT,
  clouds TEXT, min_years INTEGER, seniority TEXT,
  status TEXT NOT NULL DEFAULT 'open',
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, closed_at TEXT
);
CREATE INDEX IF NOT EXISTS jobs_seq ON jobs(seq);
CREATE INDEX IF NOT EXISTS jobs_status_score ON jobs(status, score DESC);
CREATE INDEX IF NOT EXISTS jobs_company ON jobs(company_key, status);

CREATE TABLE IF NOT EXISTS companies (
  company_key TEXT PRIMARY KEY, name TEXT, ats TEXT,
  last_ok TEXT, last_error TEXT, last_error_at TEXT, fail_streak INTEGER DEFAULT 0,
  jobs_total INTEGER, jobs_matched INTEGER
);

CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, stats TEXT
);
"""

_COLS = ["job_id", "dup_key", "seq", "source", "source_id", "company_key", "company", "title", "apply_url", "job_url",
         "location", "locations", "country", "workplace", "employment_type", "department", "posted_at",
         "updated_at", "salary_min", "salary_max", "salary_currency", "description", "company_tier", "h1b",
         "score", "score_reasons", "sponsorship", "sponsorship_evidence", "clouds", "min_years", "seniority",
         "status", "first_seen", "last_seen", "closed_at"]
_JSON = {"locations", "h1b", "score_reasons", "clouds"}


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(jobs)")}
        if "dup_key" not in cols:          # migrate databases created before dup_key existed
            self.db.execute("ALTER TABLE jobs ADD COLUMN dup_key TEXT")
        self.db.execute("CREATE INDEX IF NOT EXISTS jobs_dup ON jobs(dup_key)")

    def close(self):
        self.db.commit()
        self.db.close()

    def _next_seq(self) -> int:
        return (self.db.execute("SELECT COALESCE(MAX(seq), 0) FROM jobs").fetchone()[0]) + 1

    def upsert(self, jobs: list[Job], ts: str) -> tuple[list[str], list[str]]:
        """Insert new jobs, refresh existing ones. Returns (new_ids, reopened_ids)."""
        new, reopened = [], []
        seq = self._next_seq()
        for j in jobs:
            row = self.db.execute("SELECT status FROM jobs WHERE job_id=?", (j.job_id,)).fetchone()
            d = j.to_dict()
            vals = {k: (json.dumps(d[k]) if k in _JSON else d.get(k)) for k in _COLS if k in d}
            if row is None:
                vals.update(seq=seq, status="open", first_seen=ts, last_seen=ts, closed_at=None)
                seq += 1
                cols = list(vals)
                self.db.execute(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                [vals[c] for c in cols])
                new.append(j.job_id)
            else:
                vals.update(last_seen=ts, status="open", closed_at=None)
                if row["status"] == "closed":   # came back: give it a new seq so the applier sees it again
                    vals["seq"] = seq
                    seq += 1
                    reopened.append(j.job_id)
                sets = ",".join(f"{c}=?" for c in vals if c != "job_id")
                self.db.execute(f"UPDATE jobs SET {sets} WHERE job_id=?",
                                [vals[c] for c in vals if c != "job_id"] + [j.job_id])
        return new, reopened

    def close_missing(self, company_key: str, seen_ids: set[str], ts: str) -> list[str]:
        rows = self.db.execute("SELECT job_id FROM jobs WHERE company_key=? AND status='open'", (company_key,))
        gone = [r[0] for r in rows if r[0] not in seen_ids]
        self.db.executemany("UPDATE jobs SET status='closed', closed_at=? WHERE job_id=?", [(ts, g) for g in gone])
        return gone

    def company_result(self, key: str, name: str, ats: str, ts: str, total: int | None, matched: int | None,
                       error: str | None):
        if error:
            self.db.execute(
                """INSERT INTO companies(company_key,name,ats,last_error,last_error_at,fail_streak)
                   VALUES(?,?,?,?,?,1)
                   ON CONFLICT(company_key) DO UPDATE SET last_error=excluded.last_error,
                   last_error_at=excluded.last_error_at, fail_streak=fail_streak+1""",
                (key, name, ats, error[:300], ts))
        else:
            self.db.execute(
                """INSERT INTO companies(company_key,name,ats,last_ok,fail_streak,jobs_total,jobs_matched)
                   VALUES(?,?,?,?,0,?,?)
                   ON CONFLICT(company_key) DO UPDATE SET last_ok=excluded.last_ok, fail_streak=0,
                   jobs_total=excluded.jobs_total, jobs_matched=excluded.jobs_matched""",
                (key, name, ats, ts, total, matched))

    def log_run(self, started: str, stats: dict):
        self.db.execute("INSERT INTO runs(started,finished,stats) VALUES(?,?,?)", (started, now(), json.dumps(stats)))
        self.db.execute("DELETE FROM runs WHERE run_id NOT IN (SELECT run_id FROM runs ORDER BY run_id DESC LIMIT 500)")

    def prune(self, closed_days: int = 30):
        self.db.execute("DELETE FROM jobs WHERE status='closed' AND closed_at < datetime('now', ?)",
                        (f"-{closed_days} days",))

    def rows(self, where: str = "1", params: tuple = (), order: str = "score DESC, seq DESC") -> list[dict]:
        out = []
        for r in self.db.execute(f"SELECT * FROM jobs WHERE {where} ORDER BY {order}", params):
            d = dict(r)
            for k in _JSON:
                d[k] = json.loads(d[k]) if d.get(k) else ([] if k != "h1b" else {})
            out.append(d)
        return out
