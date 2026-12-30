"""Command line: python -m outbound check|run campaign.yaml"""

import argparse
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .config import load_campaign
from .filters import History
from .models import PipelineError
from .runner import plan, run


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("use the format YYYY-MM-DD") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="outbound", description="Plan an outreach campaign from a lead list.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="check a campaign and its files without writing anything")
    check.add_argument("campaign", type=Path)

    go = commands.add_parser("run", help="write leads, messages and a report")
    go.add_argument("campaign", type=Path)
    go.add_argument("--start", type=_date, default=None, metavar="YYYY-MM-DD", help="first send date (default: today)")
    go.add_argument("--out", type=Path, default=Path("output"), help="output folder (default: output)")
    go.add_argument("--history", type=Path, default=Path("data/history.db"), help="record of people already contacted")
    go.add_argument("--commit", action="store_true", help="record these leads as contacted, so later runs skip them")
    args = parser.parse_args(argv)

    try:
        campaign = load_campaign(args.campaign)
        if args.command == "check":
            result = plan(campaign, date.today(), set())
            print(f"OK: {campaign.name} has {result.total} leads and {len(campaign.steps)} steps")
            return 0
        result, folder = run(campaign, args.out, History(args.history), args.start or date.today(), args.commit)
    except (PipelineError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"{campaign.name}: {result.total} leads imported")
    print(f"  {len(result.kept)} ready to contact, {len(result.messages)} messages drafted")
    print(f"  {len(result.skipped)} skipped")
    for reason, count in result.reasons.items():
        print(f"    {count:>4}  {reason}")
    print(f"\nReport: {folder / 'report.html'}")
    if args.commit:
        print("Leads recorded as contacted.")
    else:
        print("Preview only. Add --commit to record these leads as contacted.")
    return 0
