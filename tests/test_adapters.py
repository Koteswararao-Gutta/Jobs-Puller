"""Adapter parsing against small recorded-shape payloads (no network)."""
import asyncio

from jobs_puller.adapters import ashby, greenhouse, lever
from jobs_puller.models import Company


class FakeHttp:
    def __init__(self, payload):
        self.payload = payload

    async def get_json(self, url, **kw):
        return self.payload


def run(coro):
    return asyncio.run(coro)


def test_greenhouse():
    payload = {"jobs": [{
        "id": 42, "title": "ML Engineer", "absolute_url": "https://job-boards.greenhouse.io/x/jobs/42",
        "location": {"name": "Seattle, WA"}, "company_name": "X", "first_published": "2026-11-01T00:00:00Z",
        "updated_at": "2026-11-02T00:00:00Z", "content": "&lt;p&gt;Build &amp;amp; ship &lt;b&gt;LLM&lt;/b&gt; apps&lt;/p&gt;",
        "departments": [{"name": "Eng"}], "offices": [{"name": "Seattle"}],
        "metadata": [{"name": "Location Type", "value": "Hybrid"}],
    }]}
    [j] = run(greenhouse.fetch(FakeHttp(payload), Company("X", "greenhouse", "x")))
    assert j.source_id == "42" and j.title == "ML Engineer" and j.workplace == "Hybrid"
    assert "Build & ship LLM apps" in j.description
    assert j.apply_url.endswith("/42")


def test_lever():
    payload = [{
        "id": "abc", "text": "AI Engineer", "hostedUrl": "https://jobs.lever.co/x/abc",
        "applyUrl": "https://jobs.lever.co/x/abc/apply", "categories": {"location": "Austin, TX",
        "commitment": "Full-time", "team": "AI", "allLocations": ["Austin, TX"]}, "country": "US",
        "workplaceType": "remote", "createdAt": 1764547200000, "descriptionPlain": "Intro",
        "lists": [{"text": "Requirements", "content": "<li>Python</li>"}], "additionalPlain": "Benefits",
        "salaryRange": {"min": 150000, "max": 200000, "currency": "USD"},
    }]
    [j] = run(lever.fetch(FakeHttp(payload), Company("X", "lever", "x")))
    assert j.apply_url.endswith("/apply") and j.country == "US" and j.salary_max == 200000
    assert "Requirements" in j.description and "Python" in j.description
    assert j.posted_at.startswith("2025-12-01")


def test_ashby_filters_title_and_unlisted():
    payload = {"jobs": [
        {"id": "1", "title": "AI Engineer", "isListed": True, "location": "NYC", "jobUrl": "u", "applyUrl": "a",
         "address": {"postalAddress": {"addressCountry": "United States"}}, "isRemote": True,
         "descriptionPlain": "LLM", "compensation": {"summaryComponents": [
             {"compensationType": "Salary", "minValue": 1e5, "maxValue": 2e5, "currencyCode": "USD"}]}},
        {"id": "2", "title": "Recruiter", "isListed": True},
        {"id": "3", "title": "AI Engineer", "isListed": False},
    ]}
    jobs = run(ashby.fetch(FakeHttp(payload), Company("X", "ashby", "x"), title_ok=lambda t: "AI" in t))
    assert [j.source_id for j in jobs] == ["1"]
    assert jobs[0].country == "US" and jobs[0].workplace == "remote" and jobs[0].salary_min == 100000


def test_google_parse_page():
    from jobs_puller.adapters import google
    row = ["123", "ML Engineer, Search", "https://apply/123", [None, "<li>Build models</li>"],
           [None, "<li>5 years of experience</li>"], "co", None, "Google", "en-US",
           [["Mountain View, CA, USA", [], "Mountain View", None, "CA", "US"]], [None, "<p>About</p>"], [2],
           [1795158483, 0]]
    html = ("<script>AF_initDataCallback({key: 'ds:1', hash: '2', data:" + __import__("json").dumps([[row], None, 1, 20])
            + ", sideChannel: {}});</script>")
    rows, total = google.parse_page(html)
    j = google.to_job(rows[0])
    assert total == 1 and j.source_id == "123" and j.country == "US" and j.location == "Mountain View, CA, USA"
    assert "Build models" in j.description and j.job_url.endswith("/123-ml-engineer-search")


def test_apple_hydration():
    from jobs_puller.adapters import apple
    import json
    inner = json.dumps({"loaderData": {"search": {"totalRecords": 1, "searchResults": [{"positionId": "9"}]}}})
    html = "window.__staticRouterHydrationData = JSON.parse(" + json.dumps(inner) + ");"
    assert apple.hydration(html)["search"]["searchResults"][0]["positionId"] == "9"
