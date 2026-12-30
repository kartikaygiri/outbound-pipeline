# Outbound Pipeline

[![tests](https://github.com/kartikaygiri/outbound-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/kartikaygiri/outbound-pipeline/actions/workflows/tests.yml)

Turn a raw lead list into a scored, de-duplicated outreach plan that you can review before anything is sent.

![Report from the sample campaign](docs/report.png)

Give it a CSV of leads and one campaign file. It works out who fits, removes anyone you shouldn't contact, writes each follow-up and explains every decision.

**It never sends anything.** You check the messages, then import them into the email tool you already use.

## Try it

You need Python 3.11 or newer.

```bash
git clone https://github.com/kartikaygiri/outbound-pipeline
cd outbound-pipeline
pip install .
outbound run examples/campaign.yaml
```

Everyone in the sample is made up:

```text
staffing_founders: 12 leads imported
  4 ready to contact, 12 messages drafted
  8 skipped
       3  Low score
       2  Do not contact
       1  Duplicate in file
       1  Invalid email
       1  Missing details
```

Open `output/staffing_founders/preview/report.html` to see the report.

## How it works

```mermaid
flowchart LR
    A[Lead CSV] --> B[Filter] --> C[Score] --> D[Write messages] --> E[Review]
```

1. **Import.** Reads common column names, so `Work Email` and `email` both work.
2. **Filter.** Removes opt-outs, badly formatted emails, duplicates and people contacted before.
3. **Score.** Rates each lead out of 100 on job title, industry and company size, and shows the points for each.
4. **Write.** Fills in your templates and picks send dates, skipping weekends. A lead with a missing detail is skipped, so nobody gets "Hi ,".
5. **Review.** Saves everything as files you can open and check.

| File | What's in it |
|---|---|
| `report.html` | Summary, scores and a sample sequence |
| `leads.csv` | Leads to contact, with the points behind each score |
| `messages.csv` | Every message, with its send date |
| `skipped.csv` | Everyone left out, and why |

## Use your own leads

1. Copy the `examples` folder to `campaigns/my_campaign`. Git ignores `campaigns/`, so your lead data stays out of the repository.
2. Replace `leads.csv` and `do_not_contact.csv`, then edit `campaign.yaml` and the templates.
3. Check your setup: `outbound check campaigns/my_campaign/campaign.yaml`
4. Preview it: `outbound run campaigns/my_campaign/campaign.yaml --start 2027-02-01`
5. When you're happy, run it again with `--commit`. Those people are recorded as contacted, and later campaigns skip them.

## Design choices

- **Whole-word matching.** A simple text search for "CTO" also matches "Dire**cto**r". This one doesn't.
- **Safe by default.** A run is only a preview until you add `--commit`.
- **Stops on a missing opt-out list.** Carrying on could message people who said no.
- **An address and opt-out line in every message.** The campaign won't load without them.
- **Protected spreadsheets.** Imported text that looks like a formula can't run when you open the results.

## Limits

- It checks an email's format, not whether the inbox exists. Verify addresses before sending.
- It doesn't find leads or track replies. If someone replies, stop their remaining messages in your email tool.
- Outreach laws differ by country. Check the ones that apply to you.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The tests cover every step above and run on each push.

## Background

I first built a larger private version while doing outbound work aimed at US staffing firms. This is a smaller rewrite of its core, with bugs fixed, tests added and all real data removed. I used AI tools to build it.

MIT licensed. Made by [Kartikay Giri](https://github.com/kartikaygiri).
