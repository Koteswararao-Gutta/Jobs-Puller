# Applier contract

The puller publishes to the `data` branch every hour. The applier reads it and never writes to it.

## Get the data (one request)

```bash
curl -sfL -o jobs.db https://raw.githubusercontent.com/Koteswararao-Gutta/Jobs-Puller/data/jobs.db
```

## Read new work with a cursor

Keep the largest `seq` you have processed. Each hourly run assigns new `seq` values to newly seen jobs, and to jobs that reopen after closing. So this query returns exactly the work you haven't seen, with no timestamps and no race conditions:

```sql
SELECT job_id, seq, score, company, title, apply_url, job_url, location, workplace,
       employment_type, posted_at, first_seen, clouds, min_years, salary_min, salary_max,
       sponsorship, sponsorship_evidence, description
FROM jobs
WHERE seq > :cursor
  AND status = 'open'
  AND sponsorship != 'blocked'
ORDER BY score DESC;
-- then keep the first row per dup_key
```

After processing, set `cursor = MAX(seq)` from the rows you read.

Before applying to an older job, check that it is still open:

```sql
SELECT status FROM jobs WHERE job_id = :job_id;   -- 'open' | 'closed'
```

## Columns

| Column | Meaning |
|---|---|
| `job_id` | Stable id: hash of source, company and the ATS's own id. Use it as your key. |
| `dup_key` | Same for jobs with the same company, title and location. Big companies post many identical openings (Oracle lists one Nashville role 19 times), so apply once per `dup_key`. |
| `seq` | Increasing integer, assigned when a job is first seen or reopens. Use it as your cursor. |
| `source` | greenhouse, lever, ashby, workday, smartrecruiters, amazon, google, microsoft, apple, oracle_hcm |
| `apply_url` | Where to apply (the ATS application page when it has one) |
| `job_url` | The posting page |
| `score` | 0 to 100 fit score; `score_reasons` (JSON) explains it |
| `sponsorship` | `blocked` (the JD refuses sponsorship, needs citizenship or a clearance), `ok` (the JD says it sponsors), `unknown` |
| `sponsorship_evidence` | The sentence that triggered the flag |
| `clouds` | JSON list of the clouds the JD names: `aws`, `gcp`, `azure`. Use it to pick the resume variant. |
| `min_years` | Largest "N+ years" requirement found in the JD |
| `seniority` | `staff`, `senior`, `mid` or `junior`, from the title |
| `description` | Full JD as plain text, for resume tailoring |
| `h1b` | JSON with the employer's LCA counts: `lca_count`, `ai_lcas`, `transfer_lcas`, `median_wage` |
| `status`, `first_seen`, `last_seen`, `closed_at` | Lifecycle. A job closes only when its company was fetched successfully and the job was missing. |

## Other files on the `data` branch

| File | Use |
|---|---|
| `feed/new.json` | Jobs that were new or reopened in the last run, with full details. Good enough if you poll every hour without missing runs. |
| `feed/closed.json` | `job_id`s closed in the last run |
| `feed/open.jsonl.gz` | Every open job, one JSON object per line |
| `by_source/{greenhouse,lever,ashby,workday,smartrecruiters,amazon,google,microsoft,apple,oracle_hcm}.json` | Open jobs per platform, without descriptions |
| `health.json` | Last run's stats and the boards that failed |
| `README.md` | Human summary with the top 100 jobs |

The cursor query on `jobs.db` is the reliable path: missing an hourly run never loses a job.
