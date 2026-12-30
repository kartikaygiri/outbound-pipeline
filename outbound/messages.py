"""Fill in templates and plan when each message goes out."""

import re
from datetime import date, timedelta
from pathlib import Path

from .models import Lead, Message, PipelineError

VARIABLE = re.compile(r"\{\{\s*(\w+)\s*(?:\|([^{}]*))?\}\}")
LEAD_FIELDS = {"first_name", "last_name", "title", "company", "industry", "location"}
SENDER_FIELDS = {"sender_name", "sender_company"}


class MissingValue(Exception):
    """A template needs a value this lead does not have."""


def load_template(path: Path) -> tuple[str, str]:
    """Return (subject, body). The first line must be 'Subject: ...'."""
    if not path.is_file():
        raise PipelineError(f"Template not found: {path}")
    first, _, body = path.read_text(encoding="utf-8-sig").partition("\n")
    if not first.startswith("Subject:") or not first[8:].strip() or not body.strip():
        raise PipelineError(f"{path.name} must start with 'Subject: ...' followed by a message")
    text = first + body
    unknown = {m[1] for m in VARIABLE.finditer(text)} - LEAD_FIELDS - SENDER_FIELDS
    if unknown:
        raise PipelineError(f"{path.name} uses unknown variables: {', '.join(sorted(unknown))}")
    if re.search(r"\{\{|\}\}", VARIABLE.sub("", text)):
        raise PipelineError(f"{path.name} has a broken {{{{variable}}}}")
    return first[8:].strip(), body.strip()


def render(text: str, values: dict[str, str]) -> str:
    """Replace {{name}}, or {{name|fallback}} when the value may be empty."""

    def replace(match: re.Match) -> str:
        value = values.get(match[1]) or (match[2] or "").strip()
        if not value:
            raise MissingValue(match[1])
        return value

    return VARIABLE.sub(replace, text)


def send_dates(start: date, days: list[int]) -> list[date]:
    """Turn day offsets into dates, moving weekends to Monday and never sharing a day."""
    dates: list[date] = []
    for offset in days:
        day = start + timedelta(days=offset)
        if dates and day <= dates[-1]:
            day = dates[-1] + timedelta(days=1)
        while day.weekday() >= 5:
            day += timedelta(days=1)
        dates.append(day)
    return dates


def build_messages(lead: Lead, steps: list[dict], sender: dict, start: date) -> list[Message]:
    values = {name: getattr(lead, name) for name in LEAD_FIELDS}
    values |= {"sender_name": sender["name"], "sender_company": sender["company"]}
    footer = f"{sender['company']}, {sender['address']}\n{sender['opt_out']}"
    dates = send_dates(start, [step["day"] for step in steps])
    return [
        Message(
            lead=lead,
            step=number,
            send_on=day.isoformat(),
            subject=render(step["subject"], values),
            body=f"{render(step['body'], values)}\n\n--\n{footer}",
        )
        for number, (step, day) in enumerate(zip(steps, dates), start=1)
    ]
