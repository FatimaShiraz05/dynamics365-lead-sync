"""Tests. Expected results were worked out by hand from the sample file and the rules in the README."""
from pathlib import Path

import pytest

from leadsync import clean
from leadsync.dataverse import Dataverse, DataverseError
from leadsync.sync import counts, main, report_csv, sync
from mock_dataverse import SECRET, FakeDataverse

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "sample" / "enquiries-2026-11.csv").read_bytes()
HEAD = "submitted,name,email,phone,company,interest,message\n"


def seed(fake):
    fake.add_lead(firstname="Aina", lastname="Rahman", emailaddress1="aina.rahman@example.com",
                  mobilephone="+60120001001", companyname="Aina Trading Example",
                  subject="Website enquiry: Stock report", description="Need a weekly stock report.", leadsourcecode=8)
    fake.add_lead(firstname="Priya", lastname="Nair", emailaddress1="priya.nair@example.org",
                  mobilephone="+60120003003", companyname="Old Company Example",
                  subject="Website enquiry: Invoice reminders",
                  description="Chasing unpaid invoices takes too long.", leadsourcecode=8)


def client(fake, secret=SECRET, sleeps=None):
    return Dataverse(fake.url, fake.token_url, "demo-client", secret,
                     sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


@pytest.fixture
def fake():
    with FakeDataverse() as f:
        seed(f)
        yield f


# ---------- cleaning ----------
@pytest.mark.parametrize("raw,want", [
    ("012-345 6789", "+60123456789"), ("+60 11-2345 6789", "+601123456789"), ("60123456789", "+60123456789"),
    ("(012) 345-6789", "+60123456789"), ("03-1234 5678", None), ("012-345", None), ("0123456789012", None),
    ("abc", None), ("", None), ("+65 9123 4567", None)])
def test_malaysian_mobile(raw, want):
    assert clean.malaysian_mobile(raw) == want


def test_split_name():
    assert clean.split_name("Mei Ling Tan") == ("Mei Ling", "Tan")
    assert clean.split_name("Kumar") == ("", "Kumar")
    assert clean.split_name("  ") == ("", "")


def test_changes_never_blanks_a_field():
    existing = {"companyname": "A", "mobilephone": "+60120000000", "firstname": "X"}
    assert clean.changes(existing, {"companyname": "", "mobilephone": "+60120000000", "firstname": "Y"}) == {"firstname": "Y"}


def test_file_problems():
    assert clean.read_csv(b"") == ([], "The file is empty.")
    assert clean.read_csv(b"name,email\nA,a@example.com\n")[1] == "Missing column(s): submitted, phone, company, interest, message."
    rows, err = clean.read_csv(("﻿" + HEAD + "2026-11-01,Zoë Example,zoe@example.com,,,,Hi\n\n").encode("utf-8"))
    assert err is None and len(rows) == 1
    rows, err = clean.read_csv((HEAD + "2026-11-01,Zoë Example,zoe@example.com,,,,Hi\r\n").encode("cp1252"))
    assert rows[0]["name"] == "Zoë Example"


def test_dry_run_on_sample():
    report, err = sync(SAMPLE)
    assert err is None
    assert [(r["line"], r["action"]) for r in report] == [
        (2, "ready"), (3, "ready"), (4, "ready"), (5, "skipped"), (6, "skipped"),
        (7, "skipped"), (8, "skipped"), (9, "ready"), (10, "ready")]
    reasons = {r["line"]: r["detail"] for r in report if r["action"] == "skipped"}
    assert reasons == {5: "Email is missing or not valid.", 6: "Same email as line 3.",
                       7: "Phone is not a Malaysian mobile number.", 8: "Submitted date must be YYYY-MM-DD."}


def test_lead_fields():
    leads, _ = clean.to_leads(clean.read_csv(SAMPLE)[0])
    kumar = next(lead for lead in leads if lead["email"] == "kumar@example.com")["fields"]
    assert kumar == {"firstname": "", "lastname": "Kumar", "emailaddress1": "kumar@example.com",
                     "companyname": "Kumar Mini Market Example", "subject": "Website enquiry: general",
                     "description": "Need help with my sales sheet.", "leadsourcecode": 8}  # no phone given
    daniel = next(lead for lead in leads if lead["email"] == "daniel.wong@example.com")["fields"]
    assert daniel["mobilephone"] == "+601100002002" and daniel["firstname"] == "Daniel"


# ---------- against the fake Dataverse ----------
def test_full_sync_on_sample(fake):
    report, err = sync(SAMPLE, client(fake))
    assert err is None
    by_line = {r["line"]: r for r in report}
    assert by_line[2]["action"] == "updated" and by_line[2]["detail"] == "Changed: companyname"
    # Priya's company is blank in the form, so the old company stays; nothing else differs.
    assert by_line[4]["action"] == "unchanged"
    assert counts(report) == {"created": 3, "updated": 1, "unchanged": 1, "skipped": 4}
    assert len(fake.leads) == 5
    assert fake.by_email("aina.rahman@example.com")["companyname"] == "Kedai Aina Example"
    assert fake.by_email("priya.nair@example.org")["companyname"] == "Old Company Example"
    assert fake.by_email("o'brien.lee@example.com")["lastname"] == "Lee"  # apostrophe survived the OData filter


def test_second_run_changes_nothing(fake):
    sync(SAMPLE, client(fake))
    report, _ = sync(SAMPLE, client(fake))
    assert counts(report) == {"unchanged": 5, "skipped": 4}
    assert len(fake.leads) == 5


def test_retry_after_429_and_500(fake):
    fake.fail_next = [429, 500]
    sleeps = []
    report, err = sync((HEAD + "2026-11-01,New Person,new@example.com,,,,Hi\n").encode(), client(fake, sleeps=sleeps))
    assert err is None and report[0]["action"] == "created"
    assert sleeps == [0.0, 0.0]  # waited the Retry-After the server gave


def test_gives_up_after_retries(fake):
    fake.fail_next = [503, 503, 503, 503]
    report, err = sync((HEAD + "2026-11-01,New Person,new@example.com,,,,Hi\n").encode(), client(fake))
    assert err is None
    assert report[0]["action"] == "failed" and report[0]["detail"] == "HTTP 503 after 3 retries."
    assert fake.by_email("new@example.com") is None


def test_wrong_secret_stops_at_once(fake):
    _report, err = sync(SAMPLE, client(fake, secret="wrong"))
    assert err.startswith("Sign-in failed (HTTP 401)")
    assert fake.log == []  # no API call was made
    assert len(fake.leads) == 2


def test_expired_token_is_renewed(fake):
    dv = client(fake)
    dv.find_lead("x@example.com")
    fake.tokens.clear()  # server forgets the token, like an expired one
    assert dv.find_lead("aina.rahman@example.com")["firstname"] == "Aina"


def test_dataverse_error_message(fake):
    dv = client(fake)
    with pytest.raises(DataverseError, match="Invalid property 'shoesize'"):
        dv.create_lead({"shoesize": 7})


def test_cli_dry_run(tmp_path, capsys):
    out = tmp_path / "r.csv"
    assert main([str(ROOT / "sample" / "enquiries-2026-11.csv"), "--dry-run", "--report", str(out)]) == 0
    assert capsys.readouterr().out.startswith("ready: 5, skipped: 4.")
    assert out.read_text(encoding="utf-8").splitlines()[0] == "line,email,action,detail"


def test_report_csv_quotes_commas():
    text = report_csv([{"line": 2, "email": "a@example.com", "action": "updated", "detail": "Changed: a, b"}])
    assert text.splitlines()[1] == '2,a@example.com,updated,"Changed: a, b"'
