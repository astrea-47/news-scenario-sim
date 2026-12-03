import json

import numpy as np
import pandas as pd

from ingest.compress import canonical_url, extract_numbers, html_to_text, item_id, looks_paywalled, top_facts
from ingest.data import correlate, to_period_start
from ingest.dedup import dedup
from ingest.queue import ManualQueue, to_markdown
from ingest.rss import parse_feed

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>Fed holds rates at 4.25%</title><link>https://ex.com/a?utm_source=rss&amp;id=7</link>
<pubDate>Wed, 02 Dec 2026 14:00:00 GMT</pubDate><description>&lt;p&gt;The Fed held rates.&lt;/p&gt;</description></item>
<item><title>No link item</title></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Paper on LLM scaling</title><link rel="alternate" href="https://arxiv.org/abs/1"/>
<updated>2026-12-02T10:00:00Z</updated><summary>We train 7 models.</summary></entry></feed>"""


def test_parse_rss_and_atom():
    r = parse_feed(RSS)
    assert len(r) == 1 and r[0]["title"] == "Fed holds rates at 4.25%"
    assert r[0]["ts"] == "2026-12-02T14:00:00+00:00"
    a = parse_feed(ATOM)
    assert a[0]["link"] == "https://arxiv.org/abs/1" and a[0]["ts"].startswith("2026-12-02T10")


def test_parse_garbage():
    assert parse_feed(b"<html>not a feed") == []


def test_canonical_url_strips_tracking():
    assert canonical_url("https://Ex.com/a?utm_source=rss&id=7#x") == "https://ex.com/a?id=7"
    assert item_id("https://ex.com/a?utm_source=x&id=7") == item_id("https://ex.com/a?id=7")


def test_facts_and_numbers():
    text = ("The Federal Reserve kept its benchmark rate unchanged on Wednesday. "
            "Officials held the range at 4.25% to 4.50% for a third meeting. "
            "Inflation rose 2.9% in November, above the 2% target. "
            "The weather was pleasant in Washington that afternoon for everyone involved.")
    facts = top_facts("Fed holds rates at 4.25%", text)
    assert len(facts) == 3
    assert any("4.25%" in f for f in facts)
    nums = extract_numbers(text)
    assert "4.25%" in nums and "2.9%" in nums


def test_html_and_paywall():
    html = "<html><body><nav>menu menu menu menu menu menu menu menu</nav><article><p>" + "Real paragraph text here. " * 5 + "</p></article></body></html>"
    t = html_to_text(html)
    assert "Real paragraph" in t and "menu" not in t
    assert looks_paywalled("<div>Subscribe to continue reading</div>", "short")
    assert not looks_paywalled(html, t * 10)


def test_dedup_keeps_richest():
    items = [
        {"title": "Fed holds rates steady at 4.25%", "facts": ["a"], "nums": [], "src": "A"},
        {"title": "Fed holds rates steady at 4.25% ", "facts": ["a", "b"], "nums": ["1"], "src": "B"},
        {"title": "Nvidia unveils new GPU", "facts": [], "nums": [], "src": "C"},
    ]
    out = dedup(items)
    assert len(out) == 2
    fed = next(i for i in out if "Fed" in i["title"])
    assert fed["src"] == "B" and fed["also"] == ["A"]


def test_queue_markdown(tmp_path):
    q = ManualQueue()
    q.add("SOURCE_DOWN", "finance_markets", "WSJ", "HTTP 403", url="u")
    q.add("BODY_MISSING", "finance_markets", "FT", "paywall", title="A | B", url="https://ft.com/x", id="abc123", prio=1)
    p = q.save(tmp_path)
    md = to_markdown(json.loads(p.read_text()))
    assert "WSJ" in md and "`abc123`" in md and "A / B" in md


def test_period_parsing():
    assert to_period_start("2024-Q2") == pd.Timestamp("2024-04-01")
    assert to_period_start("2024Q2") == pd.Timestamp("2024-04-01")
    assert to_period_start("2024M03") == pd.Timestamp("2024-03-01")
    assert to_period_start("2024") == pd.Timestamp("2024-01-01")
    assert to_period_start("2024-03-15") == pd.Timestamp("2024-03-15")


def test_correlate_signs_and_lag():
    rng = np.random.default_rng(0)
    idx = pd.date_range("2015-01-01", periods=120, freq="MS")
    base = np.cumprod(1 + rng.normal(0.01, 0.02, 120)) * 100
    a = pd.Series(base, idx, name="a")
    pos = correlate(a, pd.Series(base * 2, idx, name="b"))
    assert pos["pearson_r"] > 0.99 and pos["direction"] == "positive" and pos["n"] == 119
    inv = correlate(a, pd.Series(1 / base, idx, name="c"))
    assert inv["pearson_r"] < -0.95
    lead = pd.Series(np.roll(base, 3), idx, name="d")  # d(t) = a(t-3) -> a(t) matches d(t+3)
    assert correlate(a, lead, lag=3)["pearson_r"] > 0.95
    lvl = correlate(a, pd.Series(base, idx, name="e"), transform="level")
    assert "spurious" in lvl["warning"]
