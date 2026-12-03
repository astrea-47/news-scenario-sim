import json

import ingest.news as news
from ingest.http import Blocked

FEED = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Oil jumps 5% on supply cut</title><link>https://ok.com/oil</link><pubDate>{ts}</pubDate>
<description>Brent rose 5% to $82.</description></item>
<item><title>Paywalled scoop on bank merger</title><link>https://pay.com/bank</link><pubDate>{ts}</pubDate></item>
</channel></rss>"""

BODY = "<article><p>" + "Brent crude rose 5% to $82 a barrel after OPEC+ agreed to cut output by 1.2 million barrels. " * 6 + "</p></article>"


class FakeResp:
    def __init__(self, text):
        self.text = text
        self.content = text.encode()


def test_run_end_to_end(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from email.utils import format_datetime

    ts = format_datetime(datetime.now(timezone.utc))
    src = tmp_path / "s.yaml"
    src.write_text(
        "categories:\n  finance_markets:\n    feeds:\n"
        "      - {name: Good, url: 'https://ok.com/rss'}\n"
        "      - {name: Down, url: 'https://down.com/rss'}\n"
    )

    def fake_get(self, url, check_robots=True, **kw):
        if url == "https://ok.com/rss":
            return FakeResp(FEED.format(ts=ts))
        if url == "https://ok.com/oil":
            return FakeResp(BODY)
        if url == "https://pay.com/bank":
            raise Blocked("HTTP 403 https://pay.com/bank")
        raise Blocked(f"HTTP 503 {url}")

    monkeypatch.setattr(news.Fetcher, "get", fake_get)
    stats = news.run(src, tmp_path / "out")
    assert stats == {"feeds_ok": 1, "feeds_failed": 1, "items": 2, "bodies_ok": 1, "bodies_missing": 1}
    out = json.loads(next((tmp_path / "out").glob("news_*.json")).read_text())
    oil = next(i for i in out["items"] if "Oil" in i["title"])
    assert oil["status"] == "full" and "5%" in oil["nums"] and oil["facts"]
    q = json.loads((tmp_path / "out" / "manual_queue.json").read_text())["entries"]
    assert {e["kind"] for e in q} == {"SOURCE_DOWN", "BODY_MISSING"}
