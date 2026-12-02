# Jobs-Puller

Pulls every open AI and ML engineering job from US companies that sponsor H-1B visas (about 430 job boards today, drawn from the top 2,000 sponsors), every hour. It scores each job against a profile and publishes a feed that a separate applier reads. It only finds jobs; it never applies.

## How it works

```
config/h1b_employers.csv  ← DOL LCA data, ranked (monthly workflow)
config/companies.yaml     ← sponsors whose Greenhouse / Lever / Ashby / SmartRecruiters board was found
config/workday.yaml       ← large sponsors on Workday (not pulled from the cloud, see below)
config/manual.yaml        ← hand-picked AI companies
            │
            ▼  hourly GitHub Action (pull-jobs.yml)
   adapters fetch every board in parallel  →  matcher scores  →  SQLite  →  feeds
            │
            ▼
   `data` branch: jobs.db, feed/new.json, feed/open.jsonl.gz, by_source/*.json, README.md
```

| Source | API | Requests per company |
|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` | 1 |
| Lever | `api.lever.co/v0/postings/{slug}?mode=json` | 1 |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{slug}` | 1 |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{slug}/postings` | 1 + 1 per matching job |
| Workday | `{tenant}.wdN.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` | a few searches + 1 per matching job |
| Amazon | `amazon.jobs/en/search.json` | about 20 searches |
| Google | results pages with embedded job data | about 20 pages |
| Microsoft | `apply.careers.microsoft.com/api/pcsx` | searches + 1 per matching job |
| Apple | search and detail pages with embedded data | searches + 1 per matching job |
| Oracle HCM (JPMorgan, Oracle) | `{tenant}.fa.oraclecloud.com/hcmRestApi/.../recruitingCEJobRequisitions` | searches + 1 per matching US job |

## Known limits

- **Workday** (NVIDIA, Salesforce, Adobe, Intel, banks and others) returns HTTP 429 to cloud and GitHub Actions IP addresses, so the hourly job skips it. The adapter works from a normal home connection: `python -m jobs_puller run --companies config/workday.yaml`.
- **Meta** (429) and **Netflix** (403) refuse cloud IP addresses, so they are not covered. Google, Microsoft, Apple, JPMorgan and Oracle have their own adapters.

## Matching (`config/profile.yaml`)

All matching rules live in this one file, so a profile change takes effect on the next hourly run.

- **Title gate:** each title is graded strong, good, weak or excluded. Interns, managers, directors, hardware and PhD research titles are excluded.
- **US only:** jobs whose locations are all outside the US are dropped. Remote jobs with no country stay in.
- **Score (0 to 100):** title strength, seniority fit, AI/ML skill keywords in the description, domain, company tier, H-1B filing volume and freshness.
- **Sponsorship:** the description is checked for "no sponsorship", "US citizens only", "clearance" and "export control" phrases. A match sets `sponsorship=blocked` and records the matching text as evidence. Explicit "we sponsor" text sets `ok`.
- **Also extracted:** the clouds the JD names (AWS, GCP, Azure) and the minimum years of experience it asks for.

## Applier contract

See [docs/APPLIER.md](docs/APPLIER.md). In short: download `jobs.db` from the `data` branch, then read `WHERE seq > :cursor AND status='open' AND sponsorship!='blocked'`.

## Commands

```bash
pip install -r requirements.txt
python -m jobs_puller run                               # full pull into ./data
python -m jobs_puller run --only greenhouse --limit 20  # quick test
python -m jobs_puller discover names.txt                # find boards for company names
python -m jobs_puller h1b LCA_*.xlsx                    # rank sponsors (needs requirements-h1b.txt)
python -m jobs_puller companies                         # rebuild companies.yaml
python -m pytest -q
```

## Workflows

- `pull-jobs.yml`: hourly at :17. It restores `jobs.db` from the `data` branch, pulls, and force-pushes a single-commit `data` branch, so the branch history never grows.
- `refresh-companies.yml`: runs monthly. It downloads the newest four LCA quarters, re-ranks sponsors, rediscovers boards and commits the config.

GitHub runs scheduled workflows only from the default branch.
