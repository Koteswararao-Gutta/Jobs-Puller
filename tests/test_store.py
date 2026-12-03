from jobs_puller.models import Job
from jobs_puller.store import Store


def _job(i, company_key="greenhouse:x"):
    j = Job(source="greenhouse", source_id=str(i), company="X", title="AI Engineer", apply_url=f"https://x/{i}")
    j.company_key = company_key
    return j


def test_new_close_reopen(tmp_path):
    s = Store(tmp_path / "jobs.db")
    a, b = _job(1), _job(2)
    new, _ = s.upsert([a, b], "t1")
    assert len(new) == 2
    seqs = {r["job_id"]: r["seq"] for r in s.rows()}

    new, _ = s.upsert([a], "t2")
    assert new == []
    assert s.close_missing("greenhouse:x", {a.job_id}, "t2") == [b.job_id]
    assert {r["job_id"]: r["status"] for r in s.rows()} == {a.job_id: "open", b.job_id: "closed"}

    new, reopened = s.upsert([a, b], "t3")
    assert new == [] and reopened == [b.job_id]
    row = {r["job_id"]: r for r in s.rows()}[b.job_id]
    assert row["status"] == "open" and row["seq"] > max(seqs.values())   # applier sees it again
    assert row["first_seen"] == "t1"


def test_close_is_per_company(tmp_path):
    s = Store(tmp_path / "jobs.db")
    s.upsert([_job(1, "greenhouse:x"), _job(2, "lever:y")], "t1")
    assert s.close_missing("greenhouse:x", set(), "t2") == [_job(1).job_id]
    assert {r["status"] for r in s.rows("company_key='lever:y'")} == {"open"}


def test_gathered_marks_partial():
    from jobs_puller.models import gathered
    ok = gathered([_job(1), _job(2)])
    part = gathered([_job(1), RuntimeError("x")])
    assert not getattr(ok, "incomplete", False)
    assert part.incomplete and part.failed == 1 and len(part) == 1
