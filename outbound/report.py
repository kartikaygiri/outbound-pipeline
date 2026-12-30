"""Build a one-page HTML summary that opens in any browser, with no internet needed."""

from __future__ import annotations

from datetime import date
from html import escape
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Campaign
    from .runner import Result

CSS = """
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d2421;--mute:#5d6863;--line:#dfe2dc;--accent:#17614b;--soft:#dcebe4}
@media(prefers-color-scheme:dark){:root{--bg:#131816;--card:#1b221f;--ink:#e9eeeb;--mute:#a0aca6;
--line:#303a36;--accent:#7bc8ac;--soft:#24423a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:960px;margin:auto;padding:40px 20px 64px}h1{font-size:28px;line-height:1.2;margin:0 0 4px}
h2{font-size:18px;margin:36px 0 12px}p{margin:0;color:var(--mute)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin-top:28px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px}
.stat b{display:block;font-size:30px;line-height:1.1}.stat span{color:var(--mute);font-size:14px}
.row{display:grid;grid-template-columns:150px 1fr 32px;gap:12px;align-items:center;margin:8px 0}
.track{background:var(--soft);height:10px;border-radius:5px}.fill{background:var(--accent);height:10px;border-radius:5px}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:10px 14px;
border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}th{color:var(--mute);font-weight:600}
.num{text-align:right;font-variant-numeric:tabular-nums}
.mail{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:18px;margin-bottom:12px}
.mail p{font-size:14px;margin-bottom:8px}
.mail pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:10px 0 0}
"""


def render_report(result: Result, campaign: Campaign, start: date) -> str:
    stats = "".join(
        f'<div class="stat"><b>{value}</b><span>{label}</span></div>'
        for value, label in (
            (result.total, "leads imported"),
            (len(result.kept), "ready to contact"),
            (len(result.skipped), "skipped"),
            (len(result.messages), "messages drafted"),
        )
    )
    most = max(result.reasons.values(), default=1)
    reasons = "".join(
        f'<div class="row"><span>{escape(reason)}</span><div class="track">'
        f'<div class="fill" style="width:{count / most * 100:.0f}%"></div></div>'
        f'<span class="num">{count}</span></div>'
        for reason, count in result.reasons.items()
    ) or "<p>Nothing was skipped.</p>"
    leads = "".join(
        f"<tr><td>{escape(x.full_name)}</td><td>{escape(x.title)}</td><td>{escape(x.company)}</td>"
        + "".join(f'<td class="num">{x.breakdown[k]}</td>' for k in ("title", "industry", "headcount"))
        + f'<td class="num"><b>{x.score}</b></td></tr>'
        for x in result.kept
    )
    table = (
        '<div class="scroll"><table><thead><tr><th>Name</th><th>Title</th><th>Company</th>'
        '<th class="num">Title pts</th><th class="num">Industry pts</th><th class="num">Size pts</th>'
        f'<th class="num">Score</th></tr></thead><tbody>{leads}</tbody></table></div>'
        if leads else "<p>No leads passed the filters.</p>"
    )
    sample = ""
    if result.kept:
        top = result.kept[0]
        sample = f"<h2>Sample sequence: {escape(top.full_name)}</h2>" + "".join(
            f'<div class="mail"><p>Message {m.step}, {m.send_on}</p><strong>{escape(m.subject)}</strong>'
            f"<pre>{escape(m.body)}</pre></div>"
            for m in result.messages if m.lead is top
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(campaign.name)} report</title><style>{CSS}</style></head><body><main>"
        f"<h1>{escape(campaign.name)}</h1>"
        f"<p>Starts {start.isoformat()}. Minimum score {campaign.min_score} of 100. Nothing has been sent.</p>"
        f'<div class="stats">{stats}</div><h2>Why leads were skipped</h2>{reasons}'
        f"<h2>Ready to contact</h2>{table}{sample}</main></body></html>\n"
    )
