"""One adapter per job platform. Each is `async fetch(http, company, title_ok) -> list[Job]`.

`title_ok(title) -> bool` lets adapters that need one request per job (Workday,
SmartRecruiters) skip detail calls for titles that can never match.
"""
from . import amazon, apple, ashby, google, greenhouse, lever, microsoft, oracle_hcm, smartrecruiters, workday

ADAPTERS = {
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "workday": workday.fetch,
    "smartrecruiters": smartrecruiters.fetch,
    "amazon": amazon.fetch,
    "google": google.fetch,
    "microsoft": microsoft.fetch,
    "apple": apple.fetch,
    "oracle_hcm": oracle_hcm.fetch,
}
