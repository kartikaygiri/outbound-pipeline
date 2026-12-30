"""Load a campaign file and check it before anything runs."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .messages import load_template
from .models import PipelineError

SENDER = ("name", "company", "address", "opt_out")
RULES = ("title", "industry", "headcount")


@dataclass
class Campaign:
    name: str
    leads: Path
    do_not_contact: Path
    icp: dict
    min_score: int
    sender: dict
    steps: list[dict]


def load_campaign(path: Path) -> Campaign:
    """Paths inside the file are relative to the file itself."""
    if not path.is_file():
        raise PipelineError(f"Campaign file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise PipelineError(f"{path.name} is not valid YAML: {error}") from error
    if not isinstance(raw, dict):
        raise PipelineError(f"{path.name} is empty or not a list of settings")

    problems: list[str] = []

    def need(ok: bool, message: str) -> bool:
        if not ok:
            problems.append(message)
        return ok

    name = raw.get("name")
    need(_text(name) and bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name)),
         "name: use lowercase letters, numbers, - and _")
    for key in ("leads", "do_not_contact"):
        need(_text(raw.get(key)), f"{key}: add the path to a CSV file")

    icp = raw.get("icp") if isinstance(raw.get("icp"), dict) else {}
    for key in ("titles", "industries"):
        value = icp.get(key)
        need(isinstance(value, list) and bool(value) and all(_text(v) for v in value),
             f"icp.{key}: add a list with at least one entry")
    excluded = icp.get("exclude_titles", [])
    need(isinstance(excluded, list) and all(_text(v) for v in excluded), "icp.exclude_titles: use a list")
    size = icp.get("headcount")
    need(isinstance(size, list) and len(size) == 2 and all(_whole(n) for n in size) and size[0] <= size[1],
         "icp.headcount: use [smallest, largest]")
    weights = icp.get("weights")
    need(isinstance(weights, dict) and set(weights) == set(RULES)
         and all(_whole(w) for w in weights.values()) and sum(weights.values()) == 100,
         "icp.weights: give title, industry and headcount whole numbers that add up to 100")
    min_score = raw.get("min_score")
    need(_whole(min_score) and min_score <= 100, "min_score: use a whole number from 0 to 100")

    sender = raw.get("sender") if isinstance(raw.get("sender"), dict) else {}
    for key in SENDER:
        need(_text(sender.get(key)), f"sender.{key}: required")

    steps = raw.get("sequence")
    if need(isinstance(steps, list) and bool(steps), "sequence: add at least one step"):
        for number, step in enumerate(steps, start=1):
            ok = isinstance(step, dict) and _whole(step.get("day")) and _text(step.get("template"))
            need(ok, f"sequence step {number}: needs a day (0 or more) and a template")
        if not any(p.startswith("sequence step") for p in problems):
            days = [step["day"] for step in steps]
            need(all(a < b for a, b in zip(days, days[1:])), "sequence: each day must be later than the last")

    if problems:
        raise PipelineError(f"{path.name} needs fixing:\n" + "\n".join(f"  - {p}" for p in problems))

    base = path.parent
    loaded = []
    for step in steps:
        subject, body = load_template(base / step["template"])
        loaded.append({"day": step["day"], "subject": subject, "body": body})
    return Campaign(name, base / raw["leads"], base / raw["do_not_contact"],
                    icp, min_score, sender, loaded)


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
