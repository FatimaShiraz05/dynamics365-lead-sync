"""Website enquiries CSV -> Dynamics 365 leads.

    python -m leadsync.sync enquiries.csv --dry-run     # check the file only, no connection
    python -m leadsync.sync enquiries.csv               # needs the settings below

Settings come from environment variables (never put them in the code or the CSV):
    DATAVERSE_URL   e.g. https://yourorg.crm5.dynamics.com
    TENANT_ID, CLIENT_ID, CLIENT_SECRET   from an app registration that is an application user in Dataverse
"""
import argparse
import csv
import io
import os
import sys
from pathlib import Path

from . import clean
from .dataverse import Dataverse, DataverseError


def sync(raw: bytes, dv=None):
    """Returns (report_rows, error). With dv=None nothing is sent (dry run)."""
    rows, error = clean.read_csv(raw)
    if error:
        return [], error
    leads, problems = clean.to_leads(rows)
    report = [{"line": p["line"], "email": p["email"], "action": "skipped", "detail": p["reason"]} for p in problems]
    for lead in leads:
        entry = {"line": lead["line"], "email": lead["email"]}
        if dv is None:
            entry.update(action="ready", detail="Valid. Not sent (dry run).")
        else:
            try:
                existing = dv.find_lead(lead["email"])
                if existing is None:
                    new_id = dv.create_lead(lead["fields"])
                    entry.update(action="created", detail=f"New lead {new_id}".strip())
                else:
                    diff = clean.changes(existing, lead["fields"])
                    if diff:
                        dv.update_lead(existing["leadid"], diff)
                        entry.update(action="updated", detail="Changed: " + ", ".join(sorted(diff)))
                    else:
                        entry.update(action="unchanged", detail="Already up to date.")
            except DataverseError as err:
                entry.update(action="failed", detail=str(err))
                if "Sign-in failed" in str(err):
                    report.append(entry)
                    return sorted(report, key=lambda r: r["line"]), str(err)
        report.append(entry)
    return sorted(report, key=lambda r: r["line"]), None


def report_csv(report):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=["line", "email", "action", "detail"], lineterminator="\n")
    w.writeheader()
    w.writerows(report)
    return out.getvalue()


def counts(report):
    c = {}
    for r in report:
        c[r["action"]] = c.get(r["action"], 0) + 1
    return c


def from_env():
    need = ["DATAVERSE_URL", "TENANT_ID", "CLIENT_ID", "CLIENT_SECRET"]
    missing = [n for n in need if not os.environ.get(n)]
    if missing:
        sys.exit("Missing settings: " + ", ".join(missing) + ". Or use --dry-run.")
    token_url = os.environ.get("TOKEN_URL") or \
        f"https://login.microsoftonline.com/{os.environ['TENANT_ID']}/oauth2/v2.0/token"
    return Dataverse(os.environ["DATAVERSE_URL"], token_url, os.environ["CLIENT_ID"], os.environ["CLIENT_SECRET"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Send website enquiries to Dynamics 365 as leads.")
    ap.add_argument("csv")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default="sync-report.csv")
    a = ap.parse_args(argv)
    path = Path(a.csv)
    if not path.is_file():
        sys.exit(f"File not found: {path}")
    report, error = sync(path.read_bytes(), None if a.dry_run else from_env())
    if report:
        Path(a.report).write_text(report_csv(report), encoding="utf-8")
    print(error or ", ".join(f"{k}: {v}" for k, v in sorted(counts(report).items())) + f". Report: {a.report}")
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
