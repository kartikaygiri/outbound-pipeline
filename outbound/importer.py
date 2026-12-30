"""Read leads from a CSV, whatever the columns happen to be called."""

import csv
import io
import re
from pathlib import Path
from urllib.parse import urlsplit

from .models import Lead, PipelineError

# For each field, accepted column names in order of preference.
COLUMNS = {
    "first_name": ["first_name", "firstname", "given_name"],
    "last_name": ["last_name", "lastname", "surname"],
    "full_name": ["full_name", "name", "contact_name", "contact"],
    "email": ["email", "work_email", "email_address"],
    "title": ["title", "job_title", "position", "role", "designation"],
    "company": ["company", "company_name", "organization", "account"],
    "domain": ["domain", "company_domain", "website", "company_website", "corporate_website"],
    "industry": ["industry", "linkedin_industry", "sector", "vertical"],
    "headcount": ["headcount", "employees", "employee_count", "linkedin_employees"],
    "linkedin_url": ["linkedin_url", "person_linkedin_url", "linkedin", "profile_url"],
    "location": ["location"],
    "city": ["city"],
    "state": ["state", "region"],
}


def read_leads(path: Path) -> list[Lead]:
    if not path.is_file():
        raise PipelineError(f"Lead file not found: {path}")
    rows = open_csv(path)
    headers = {_key(h) for h in rows.fieldnames or [] if h}
    if not headers & set(COLUMNS["email"]):
        raise PipelineError(f"{path.name} needs an email column (for example 'email' or 'Work Email')")
    return [_to_lead(row) for row in rows]


def open_csv(path: Path) -> csv.DictReader:
    return csv.DictReader(io.StringIO(_decode(path), newline=""))


def clean_domain(value: str) -> str:
    """'https://www.Acme.com/about' -> 'acme.com'"""
    value = value.strip().lower()
    if not value:
        return ""
    try:
        host = urlsplit(value if "//" in value else f"//{value}").hostname or ""
    except ValueError:
        return ""
    return host.removeprefix("www.").rstrip(".")


def _decode(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")  # also strips the marker Excel adds
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_")


def _to_lead(row: dict) -> Lead:
    data = {
        _key(k): " ".join(v.split())
        for k, v in row.items()
        if isinstance(k, str) and isinstance(v, str)
    }

    def pick(field: str) -> str:
        return next((data[name] for name in COLUMNS[field] if data.get(name)), "")

    first, last = pick("first_name"), pick("last_name")
    if not first and pick("full_name"):
        first, _, rest = pick("full_name").partition(" ")
        last = last or rest

    return Lead(
        first_name=first,
        last_name=last,
        email=pick("email").lower(),
        title=pick("title"),
        company=pick("company"),
        domain=clean_domain(pick("domain")),
        industry=pick("industry"),
        headcount=pick("headcount"),
        location=pick("location") or ", ".join(p for p in (pick("city"), pick("state")) if p),
        linkedin_url=pick("linkedin_url"),
    )
