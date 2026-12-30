"""Shared data types."""

from dataclasses import dataclass, field


class PipelineError(Exception):
    """A problem the user can fix, shown without a traceback."""


@dataclass
class Lead:
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    title: str = ""
    company: str = ""
    domain: str = ""
    industry: str = ""
    headcount: str = ""
    location: str = ""
    linkedin_url: str = ""
    score: int = 0
    breakdown: dict[str, int] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


@dataclass
class Skipped:
    lead: Lead
    reason: str
    detail: str = ""


@dataclass
class Message:
    lead: Lead
    step: int
    send_on: str
    subject: str
    body: str
