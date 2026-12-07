"""Reads and cleans website enquiries. Pure Python, no network."""
import csv
import io
import re
from datetime import date

REQUIRED = ("submitted", "name", "email", "phone", "company", "interest", "message")
EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def read_csv(raw: bytes):
    """Returns (rows, error)."""
    text = decode(raw)
    if not text.strip():
        return [], "The file is empty."
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        return [], "Missing column(s): " + ", ".join(missing) + "."
    rows = []
    for line, row in enumerate(reader, start=2):
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
        if any(clean.values()):
            clean["line"] = line
            rows.append(clean)
    return rows, None


def malaysian_mobile(text):
    """'012-345 6789' or '+60 12 345 6789' -> '+60123456789'. Anything else -> None.

    Malaysian mobile numbers are 01x followed by 7 or 8 more digits (9 or 10 digits after +60).
    """
    digits = re.sub(r"[\s\-().]", "", text or "")
    if digits.startswith("+60"):
        digits = digits[3:]
    elif digits.startswith("60"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = digits[1:]
    else:
        return None
    if not re.fullmatch(r"1\d{8,9}", digits):
        return None
    return "+60" + digits


def split_name(full):
    parts = full.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return "", parts[0]
    return " ".join(parts[:-1]), parts[-1]


def strict_date(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text or ""):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def to_leads(rows):
    """Cleans rows into Dataverse lead fields.

    Returns (leads, problems). A lead is {"line", "email", "fields"}; a problem is {"line", "email", "reason"}.
    The first row for an email wins; later rows with the same email are reported as duplicates.
    """
    leads, problems, seen = [], [], {}
    for row in rows:
        email = row.get("email", "").lower()
        line = row["line"]
        if not EMAIL.match(email):
            problems.append({"line": line, "email": email, "reason": "Email is missing or not valid."})
            continue
        if email in seen:
            problems.append({"line": line, "email": email, "reason": f"Same email as line {seen[email]}."})
            continue
        if not row.get("name"):
            problems.append({"line": line, "email": email, "reason": "Name is missing."})
            continue
        if strict_date(row.get("submitted")) is None:
            problems.append({"line": line, "email": email, "reason": "Submitted date must be YYYY-MM-DD."})
            continue
        phone = None
        if row.get("phone"):
            phone = malaysian_mobile(row["phone"])
            if phone is None:
                problems.append({"line": line, "email": email, "reason": "Phone is not a Malaysian mobile number."})
                continue
        seen[email] = line
        first, last = split_name(row["name"])
        fields = {
            "firstname": first,
            "lastname": last,
            "emailaddress1": email,
            "companyname": row.get("company", ""),
            "subject": f"Website enquiry: {row.get('interest') or 'general'}"[:300],
            "description": row.get("message", "")[:2000],
            "leadsourcecode": 8,  # 8 = Web in the standard Dynamics 365 lead
        }
        if phone:
            fields["mobilephone"] = phone
        leads.append({"line": line, "email": email, "fields": fields})
    return leads, problems


def changes(existing, fields):
    """Only the fields that are filled in the enquiry and different in Dynamics. Never blanks a field."""
    return {k: v for k, v in fields.items() if v not in ("", None) and existing.get(k) != v}
