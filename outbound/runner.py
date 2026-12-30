"""Run a campaign: import, filter, score, write messages, report."""

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .config import Campaign
from .filters import DoNotContact, History, identities, is_valid_email
from .importer import read_leads
from .messages import MissingValue, build_messages
from .models import Lead, Message, Skipped
from .report import render_report
from .scoring import score_lead


@dataclass
class Result:
    total: int
    kept: list[Lead]
    skipped: list[Skipped]
    messages: list[Message]

    @property
    def reasons(self) -> dict[str, int]:
        return dict(Counter(item.reason for item in self.skipped).most_common())


def plan(campaign: Campaign, start: date, contacted: set[str]) -> Result:
    """Work out who to message and what to say. Reads files but writes nothing."""
    leads = read_leads(campaign.leads)
    blocked = DoNotContact.load(campaign.do_not_contact)
    seen: set[str] = set()
    kept: list[Lead] = []
    skipped: list[Skipped] = []
    messages: list[Message] = []

    for lead in leads:
        keys = identities(lead)
        if blocked.blocks(lead):
            skipped.append(Skipped(lead, "Do not contact"))
            continue
        if not is_valid_email(lead.email):
            skipped.append(Skipped(lead, "Invalid email", lead.email or "missing"))
            continue
        if keys & contacted:
            skipped.append(Skipped(lead, "Already contacted"))
            continue
        if keys & seen:
            skipped.append(Skipped(lead, "Duplicate in file"))
            continue
        seen |= keys

        lead.score, lead.breakdown = score_lead(lead, campaign.icp)
        if lead.score < campaign.min_score:
            skipped.append(Skipped(lead, "Low score", f"{lead.score} of 100"))
            continue
        try:
            written = build_messages(lead, campaign.steps, campaign.sender, start)
        except MissingValue as missing:
            skipped.append(Skipped(lead, "Missing details", str(missing)))
            continue
        kept.append(lead)
        messages.extend(written)

    kept.sort(key=lambda lead: -lead.score)
    messages.sort(key=lambda m: (m.send_on, -m.lead.score, m.lead.email))
    return Result(len(leads), kept, skipped, messages)


def write_outputs(result: Result, campaign: Campaign, folder: Path, start: date) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _write_csv(
        folder / "leads.csv",
        ["score", "first_name", "last_name", "email", "title", "company", "industry", "headcount",
         "location", "linkedin_url", "title_points", "industry_points", "headcount_points"],
        [[x.score, x.first_name, x.last_name, x.email, x.title, x.company, x.industry, x.headcount,
          x.location, x.linkedin_url, *(x.breakdown[k] for k in ("title", "industry", "headcount"))]
         for x in result.kept],
    )
    _write_csv(
        folder / "messages.csv",
        ["send_on", "step", "email", "first_name", "company", "subject", "body"],
        [[m.send_on, m.step, m.lead.email, m.lead.first_name, m.lead.company, m.subject, m.body]
         for m in result.messages],
    )
    _write_csv(
        folder / "skipped.csv",
        ["reason", "detail", "name", "email", "title", "company"],
        [[s.reason, s.detail, s.lead.full_name, s.lead.email, s.lead.title, s.lead.company]
         for s in result.skipped],
    )
    (folder / "report.html").write_text(render_report(result, campaign, start), encoding="utf-8")


def run(campaign: Campaign, out: Path, history: History, start: date, commit: bool) -> tuple[Result, Path]:
    """Previews share one folder. Each committed run gets its own, so it is never overwritten."""
    result = plan(campaign, start, history.load())
    folder = out / campaign.name / "preview"
    if commit:
        folder = _unused(out / campaign.name / start.isoformat())
    write_outputs(result, campaign, folder, start)
    if commit:
        history.add(result.kept, campaign.name)
    return result, folder


def _unused(folder: Path) -> Path:
    candidate, number = folder, 2
    while candidate.exists():
        candidate = folder.with_name(f"{folder.name}-{number}")
        number += 1
    return candidate


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows([[_safe(cell) for cell in row] for row in rows])


def _safe(cell: object) -> object:
    """Stop spreadsheet apps from running imported text as a formula."""
    if isinstance(cell, str) and cell.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{cell}"
    return cell
