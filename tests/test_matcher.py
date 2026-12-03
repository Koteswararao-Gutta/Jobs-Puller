from pathlib import Path

import pytest

from jobs_puller.locations import classify, classify_one
from jobs_puller.matcher import Matcher
from jobs_puller.models import Job

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def m():
    return Matcher(ROOT / "config" / "profile.yaml")


@pytest.mark.parametrize("title,tier", [
    ("AI Engineer", "strong"),
    ("Senior Generative AI Engineer", "strong"),
    ("Machine Learning Engineer II", "strong"),
    ("MLOps Engineer", "strong"),
    ("Software Engineer, LLM Inference", "strong"),
    ("Agentic AI Engineer", "strong"),
    ("Forward Deployed Engineer, AI", "strong"),
    ("Applied Scientist", "good"),
    ("Software Engineer", "weak"),
    ("Machine Learning Intern", None),
    ("Director, Machine Learning", None),
    ("Engineering Manager, AI Platform", None),
    ("AI Sales Executive", None),
    ("ASIC Verification Engineer, AI accelerators", None),
    ("Research Scientist, Reasoning", None),
    ("Accountant", None),
    ("Email Marketing Specialist", None),
])
def test_title_tier(m, title, tier):
    assert m.title_tier(title) == tier


@pytest.mark.parametrize("text,flag", [
    ("We are unable to sponsor visas for this role.", "blocked"),
    ("This position is not eligible for visa sponsorship.", "blocked"),
    ("Candidates must be authorized to work in the United States without the need for current or future "
     "employer sponsorship.", "blocked"),
    ("Must be a U.S. citizen.", "blocked"),
    ("Active TS/SCI clearance required.", "blocked"),
    ("No sponsorship available.", "blocked"),
    ("Visa sponsorship is available for this position.", "ok"),
    ("We do sponsor visas!", "ok"),
    ("We value diversity regardless of citizenship.", "unknown"),
])
def test_sponsorship(m, text, flag):
    assert m.sponsorship(text)[0] == flag


@pytest.mark.parametrize("loc,kind", [
    ("San Francisco, CA", "us"),
    ("Remote - US", "us"),
    ("New York City, NY; London, UK", "us"),
    ("Remote (US or Canada)", "us"),
    ("Toronto, Canada", "non_us"),
    ("Bangalore, IN", "non_us"),
    ("London, United Kingdom", "non_us"),
    ("Remote", "remote"),
    ("Remote U.S.", "us"),
    ("東京都中央区", "non_us"),
    ("Mohali, IND", "non_us"),
    ("Remote in the U.S.", "us"),
    ("SF Office", "us"),
    ("", "unknown"),
])
def test_location_one(loc, kind):
    assert classify_one(loc) == kind


def test_location_job():
    assert classify("", ["Remote", "Seattle, WA"]) == "us"
    assert classify("SG", ["Singapore"]) == "non_us"
    assert classify("US", []) == "us"
    assert classify("", ["Remote"]) == "unknown"


def _job(**kw):
    base = dict(source="greenhouse", source_id="1", company="X", title="AI Engineer", apply_url="https://x/1",
                location="Remote - US", description="Build RAG with LangGraph on AWS Bedrock in Python.")
    base.update(kw)
    return Job(**base)


def test_score_basic(m):
    j = m.score(_job())
    assert j is not None and j.score >= m.min_score
    assert j.country == "US" and j.workplace == "remote"
    assert "aws" in j.clouds
    assert j.sponsorship == "unknown"


def test_score_drops_non_us(m):
    assert m.score(_job(location="Berlin, Germany")) is None


def test_score_blocked_sponsorship_lowers_score(m):
    a = m.score(_job())
    b = m.score(_job(description=_job().description + " We cannot sponsor visas."))
    assert b.sponsorship == "blocked" and b.score < a.score


def test_years_penalty(m):
    a = m.score(_job(description="Python LLM RAG. 3+ years of experience."))
    b = m.score(_job(description="Python LLM RAG. 12+ years of experience."))
    assert a.min_years == 3 and b.min_years == 12 and b.score < a.score


def test_keyword_word_boundaries(m):
    j = m.score(_job(title="Software Engineer", description="We leverage storage and dragons."))
    assert j is None or "rag" not in ",".join(j.score_reasons)


def test_job_id_stable():
    assert _job().job_id == _job(title="changed").job_id


def test_location_country_codes_and_mixed():
    assert classify("", ["London, UK", "GB"]) == "non_us"
    assert classify("", ["Zürich, CH", "CH"]) == "non_us"
    assert classify("", ["Distributed", "München, Bayern, Germany", "Remote Germany"]) == "non_us"
    assert classify("", ["Remote (Singapore)", "APJ"]) == "non_us"
    assert classify("", ["San Francisco, CA", "US"]) == "us"
    assert classify("", ["Remote, Global"]) == "unknown"
    assert classify("", ["New York, NY", "London, UK"]) == "us"
    assert classify("", ["NYC"]) == "us" and classify("", ["SF", "GB"]) == "us"


def test_dup_key_groups_identical_reqs():
    a = _job(source_id="1", title="Senior Software Engineer", location="Redmond, WA")
    b = _job(source_id="2", title="Senior  software engineer", location="Redmond, WA")
    assert a.job_id != b.job_id and a.dup_key == b.dup_key


def test_stale_postings_score_lower(m):
    fresh = m.score(_job(posted_at="2026-12-01T00:00:00Z"))
    old = m.score(_job(posted_at="2025-01-01T00:00:00Z"))
    assert old.score < fresh.score
