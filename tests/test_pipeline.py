import csv
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml

from outbound.cli import main
from outbound.config import load_campaign
from outbound.filters import DoNotContact, History, identities, is_valid_email
from outbound.importer import clean_domain, read_leads
from outbound.messages import MissingValue, load_template, render, send_dates
from outbound.models import Lead, PipelineError
from outbound.runner import _safe, plan, run
from outbound.scoring import has_phrase, parse_headcount, score_lead

EXAMPLES = Path(__file__).parent.parent / "examples"
START = date(2027, 1, 7)  # a Thursday


@pytest.fixture
def folder(tmp_path):
    return Path(shutil.copytree(EXAMPLES, tmp_path / "examples"))


def edit(folder, change):
    path = folder / "campaign.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(raw)
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


def rows(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


# Import

def test_reads_common_column_names(folder):
    lead = read_leads(folder / "leads.csv")[0]
    assert (lead.first_name, lead.title, lead.domain) == ("Maya", "Founder & CEO", "northwind-talent.example")
    assert lead.location == "Austin, TX"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_reads_excel_encodings(tmp_path, encoding):
    path = tmp_path / "leads.csv"
    path.write_bytes("Email,Full Name\nZOE@a.example,Zoë van Dam\n".encode(encoding))
    lead = read_leads(path)[0]
    assert (lead.email, lead.first_name, lead.last_name) == ("zoe@a.example", "Zoë", "van Dam")


def test_survives_short_and_long_rows(tmp_path):
    path = tmp_path / "leads.csv"
    path.write_text("email,title,company\na@a.example\nb@b.example,CEO,B,extra,cells\n")
    assert [x.email for x in read_leads(path)] == ["a@a.example", "b@b.example"]


def test_needs_an_email_column(tmp_path):
    path = tmp_path / "leads.csv"
    path.write_text("name\nMaya\n")
    with pytest.raises(PipelineError, match="email column"):
        read_leads(path)


@pytest.mark.parametrize("value, expected", [
    ("https://www.Acme.com/about?x=1", "acme.com"), ("acme.com", "acme.com"),
    ("http://acme.com:8080", "acme.com"), ("", ""), ("http://[bad", ""),
])
def test_clean_domain(value, expected):
    assert clean_domain(value) == expected


# Scoring

@pytest.mark.parametrize("text, phrase, expected", [
    ("Director of Sales", "CTO", False), ("Hospitality", "IT", False), ("CTO & Founder", "cto", True),
    ("Founder/CEO", "CEO", True), ("Co-Founder", "Founder", True), ("", "CEO", False),
])
def test_matches_whole_words(text, phrase, expected):
    assert has_phrase(text, [phrase]) is expected


@pytest.mark.parametrize("value, expected", [
    ("11-50", (11, 50)), ("1,001-5,000", (1001, 5000)), ("10,001+", (10001, float("inf"))),
    ("42", (42, 42)), ("51 to 200", (51, 200)), ("", None), ("unknown", None),
])
def test_parse_headcount(value, expected):
    assert parse_headcount(value) == expected


def test_score_and_breakdown(folder):
    icp = load_campaign(folder / "campaign.yaml").icp
    lead = Lead(title="Owner", industry="Staffing", headcount="10,001+")
    assert score_lead(lead, icp) == (80, {"title": 45, "industry": 35, "headcount": 0})


def test_excluded_titles_score_nothing(folder):
    icp = load_campaign(folder / "campaign.yaml").icp
    assert score_lead(Lead(title="Vice President"), icp)[0] == 0
    assert score_lead(Lead(title="President"), icp)[0] == 45


# Filters

@pytest.mark.parametrize("email, expected", [
    ("a.b+c@sub.acme.co.in", True), ("a@acme", False), ("a@@acme.com", False), ("a b@acme.com", False),
    (".a@acme.com", False), ("a@-acme.com", False), ("", False), ("a@acme.com\n", False),
])
def test_email_format(email, expected):
    assert is_valid_email(email) is expected


def test_blocks_people_companies_and_subdomains():
    blocked = DoNotContact({"x@one.example"}, {"two.example"})
    assert blocked.blocks(Lead(email="x@one.example"))
    assert not blocked.blocks(Lead(email="y@one.example"))
    assert blocked.blocks(Lead(email="y@mail.two.example"))
    assert blocked.blocks(Lead(email="y@gmail.example", domain="two.example"))
    assert not blocked.blocks(Lead(email="y@not-two.example"))


def test_missing_opt_out_list_stops_the_run(folder):
    (folder / "do_not_contact.csv").unlink()
    with pytest.raises(PipelineError, match="Do-not-contact"):
        plan(load_campaign(folder / "campaign.yaml"), START, set())


def test_same_person_with_a_new_email_is_recognised():
    old = Lead(email="a@old.example", linkedin_url="https://www.linkedin.com/in/Maya/?trk=1")
    new = Lead(email="a@new.example", linkedin_url="linkedin.com/in/maya")
    assert identities(old) & identities(new) == {"linkedin:maya"}


# Messages

def test_render_uses_fallback_or_reports_the_gap():
    assert render("Hi {{first_name|there}}", {"first_name": ""}) == "Hi there"
    assert render("Hi {{ first_name }}", {"first_name": "Maya"}) == "Hi Maya"
    with pytest.raises(MissingValue, match="first_name"):
        render("Hi {{first_name}}", {"first_name": ""})


def test_lead_data_is_never_treated_as_a_template():
    assert render("{{company}}", {"company": "{{sender_name}}"}) == "{{sender_name}}"


@pytest.mark.parametrize("text, error", [
    ("Hello", "must start"), ("Subject: Hi\n\n", "must start"),
    ("Subject: Hi\n{{budget}}", "unknown variables: budget"), ("Subject: Hi\n{{first_name}", "broken"),
])
def test_bad_templates_are_rejected(tmp_path, text, error):
    path = tmp_path / "t.txt"
    path.write_text(text)
    with pytest.raises(PipelineError, match=error):
        load_template(path)


def test_weekends_move_to_monday_without_sharing_a_day():
    # Thursday, Saturday, Sunday and Monday
    dates = send_dates(START, [0, 2, 3, 4])
    assert [d.isoformat() for d in dates] == ["2027-01-07", "2027-01-11", "2027-01-12", "2027-01-13"]


# Campaign file

@pytest.mark.parametrize("change, error", [
    (lambda c: c.update(name="../escape"), "name:"),
    (lambda c: c["icp"]["weights"].update(title=50), "add up to 100"),
    (lambda c: c["icp"].update(headcount=[200, 5]), "icp.headcount"),
    (lambda c: c["icp"].update(titles="CEO"), "icp.titles"),
    (lambda c: c["sender"].pop("opt_out"), "sender.opt_out"),
    (lambda c: c.update(min_score=True), "min_score"),
    (lambda c: c["sequence"][1].update(day=0), "later than the last"),
    (lambda c: c.update(sequence=[]), "at least one step"),
    (lambda c: c.update(leads=None), "leads:"),
])
def test_bad_campaigns_are_explained(folder, change, error):
    with pytest.raises(PipelineError, match=re.escape(error)):
        load_campaign(edit(folder, change))


@pytest.mark.parametrize("text", ["", "- a", "name: [", "icp: 3"])
def test_malformed_campaign_files_do_not_crash(tmp_path, text):
    path = tmp_path / "c.yaml"
    path.write_text(text)
    with pytest.raises(PipelineError):
        load_campaign(path)


# Whole pipeline

def test_sample_campaign(folder, tmp_path):
    campaign = load_campaign(folder / "campaign.yaml")
    result, out = run(campaign, tmp_path / "out", History(tmp_path / "h.db"), START, commit=False)
    assert result.total == 12 == len(result.kept) + len(result.skipped)
    assert {x.first_name for x in result.kept} == {"Maya", "Daniel", "Priya", "Owen"}
    assert result.reasons == {
        "Low score": 3, "Do not contact": 2, "Duplicate in file": 1, "Invalid email": 1, "Missing details": 1,
    }
    messages = rows(out / "messages.csv")
    assert len(messages) == 12
    for message in messages:
        assert "{{" not in message["subject"] + message["body"]
        assert campaign.sender["opt_out"] in message["body"]
        assert campaign.sender["address"] in message["body"]
    assert not (tmp_path / "h.db").exists()


def test_commit_prevents_a_second_contact_and_keeps_old_files(folder, tmp_path):
    campaign = load_campaign(folder / "campaign.yaml")
    history = History(tmp_path / "data" / "h.db")
    _, first_out = run(campaign, tmp_path, history, START, commit=True)
    second, second_out = run(campaign, tmp_path, history, START, commit=True)
    assert second.kept == [] and second.reasons["Already contacted"] == 5  # four kept leads and one duplicate row
    assert first_out != second_out
    assert len(rows(first_out / "leads.csv")) == 4


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@x", "\tx"])
def test_spreadsheet_formulas_are_neutralised(value):
    assert _safe(value) == f"'{value}"


def test_report_escapes_lead_data(folder, tmp_path):
    (folder / "leads.csv").write_text(
        "first name,email,title,company,industry,employees\n"
        "<script>x</script>,a@a.example,CEO,<b>A</b>,Staffing,11-50\n"
    )
    _, out = run(load_campaign(folder / "campaign.yaml"), tmp_path, History(tmp_path / "h.db"), START, False)
    report = (out / "report.html").read_text(encoding="utf-8")
    assert "<script>" not in report and "&lt;script&gt;" in report


def test_command_line(folder, tmp_path, capsys):
    args = ["--out", str(tmp_path / "o"), "--history", str(tmp_path / "h.db"), "--start", "2027-01-07"]
    assert main(["check", str(folder / "campaign.yaml")]) == 0
    assert main(["run", str(folder / "campaign.yaml"), *args]) == 0
    assert "4 ready to contact, 12 messages drafted" in capsys.readouterr().out
    assert main(["run", str(tmp_path / "missing.yaml"), *args]) == 1
    assert "Campaign file not found" in capsys.readouterr().err


def test_damaged_history_is_reported(folder, tmp_path, capsys):
    (tmp_path / "h.db").write_text("not a database, just some text that is long enough")
    args = ["--out", str(tmp_path), "--history", str(tmp_path / "h.db")]
    assert main(["run", str(folder / "campaign.yaml"), *args]) == 1
    assert "not a readable history file" in capsys.readouterr().err
