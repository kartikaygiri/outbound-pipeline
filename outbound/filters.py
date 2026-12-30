"""Decide who must not be contacted: invalid, duplicate, opted out or already contacted."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .importer import clean_domain, open_csv
from .models import Lead, PipelineError

EMAIL = re.compile(r"[a-z0-9_%+'-]+(\.[a-z0-9_%+'-]+)*@([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}")


def is_valid_email(email: str) -> bool:
    """Check the format only. This does not prove that the mailbox exists."""
    return bool(EMAIL.fullmatch(email))


def identities(lead: Lead) -> set[str]:
    """Every key that identifies this person, so a match on any one counts."""
    keys = {f"email:{lead.email}"} if lead.email else set()
    match = re.search(r"linkedin\.com/in/([^/?#\s]+)", lead.linkedin_url, re.IGNORECASE)
    if match:
        keys.add(f"linkedin:{match.group(1).lower()}")
    return keys


class DoNotContact:
    """People and companies that must never be messaged."""

    def __init__(self, emails: set[str], domains: set[str]):
        self.emails = emails
        self.domains = domains

    @classmethod
    def load(cls, path: Path) -> "DoNotContact":
        # Fail loudly: silently ignoring a missing opt-out list would message people who said no.
        if not path.is_file():
            raise PipelineError(f"Do-not-contact file not found: {path}")
        rows = open_csv(path)
        if not {"email", "domain"} <= set(rows.fieldnames or []):
            raise PipelineError(f"{path.name} needs the columns: email, domain")
        emails, domains = set(), set()
        for row in rows:
            if email := (row["email"] or "").strip().lower():
                emails.add(email)
            if domain := clean_domain(row["domain"] or ""):
                domains.add(domain)
        return cls(emails, domains)

    def blocks(self, lead: Lead) -> bool:
        hosts = {lead.domain, lead.email.rpartition("@")[2]} - {""}
        return lead.email in self.emails or any(
            host == domain or host.endswith(f".{domain}") for host in hosts for domain in self.domains
        )


class History:
    """Remembers who was already contacted, across every campaign."""

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> set[str]:
        if not self.path.is_file():
            return set()
        with closing(self._connect()) as db:
            return {key for (key,) in db.execute("SELECT identity FROM contacted")}

    def add(self, leads: list[Lead], campaign: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rows = [(key, campaign) for lead in leads for key in sorted(identities(lead))]
        with closing(self._connect()) as db, db:
            db.executemany("INSERT OR IGNORE INTO contacted (identity, campaign) VALUES (?, ?)", rows)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS contacted ("
                "identity TEXT PRIMARY KEY, campaign TEXT NOT NULL, "
                "added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
        except sqlite3.DatabaseError as error:
            db.close()
            raise PipelineError(f"{self.path} is not a readable history file: {error}") from error
        return db
