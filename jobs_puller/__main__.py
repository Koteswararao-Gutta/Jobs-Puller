import argparse
import logging
import sys

from .discover import discover
from .run import run


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobs_puller")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="pull all companies, update data/")
    r.add_argument("--companies", default="config/companies.yaml,config/workday.yaml")
    r.add_argument("--profile", default="config/profile.yaml")
    r.add_argument("--out", default="data")
    r.add_argument("--only", help="comma list of ATS names or company names")
    r.add_argument("--limit", type=int)
    d = sub.add_parser("discover", help="find ATS boards for a list of company names")
    d.add_argument("names")
    d.add_argument("--out", default="config/discovered.yaml")
    h = sub.add_parser("h1b", help="rank H-1B sponsors from DOL LCA xlsx files")
    h.add_argument("files", nargs="+")
    h.add_argument("--out", default="config/h1b_employers.csv")
    h.add_argument("--top", type=int, default=5000)
    c = sub.add_parser("companies", help="build config/companies.yaml from H-1B ranking + discovered boards")
    c.add_argument("--h1b", default="config/h1b_employers.csv")
    c.add_argument("--discovered", default="config/discovered.yaml")
    c.add_argument("--manual", default="config/manual.yaml")
    c.add_argument("--out", default="config/companies.yaml")
    c.add_argument("--top", type=int, default=1000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if a.cmd == "run":
        stats = run(a.companies, a.profile, a.out, a.only, a.limit)
        # fail the job only if almost everything failed (network down), not for a few broken boards
        if stats["companies"] and stats["companies_failed"] > 0.5 * stats["companies"]:
            sys.exit(2)
    elif a.cmd == "companies":
        from .companies import build as build_companies
        print("companies written:", build_companies(a.h1b, a.discovered, a.manual, a.out, a.top))
    elif a.cmd == "h1b":
        from .h1b import build
        print("employers written:", build(a.files, a.out, a.top))
    else:
        found, missing = discover(a.names, a.out)
        print(f"found {len(found)}, missing {len(missing)}")
        for m in missing:
            print("MISSING", m)


if __name__ == "__main__":
    main()
