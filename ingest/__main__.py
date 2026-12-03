"""CLI: python -m ingest {news|doctor|pdf|queue-md|corr} ..."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ingest")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("news", help="collect + compress news")
    n.add_argument("--sources", default="sources/news.yaml")
    n.add_argument("--out", default="out")
    n.add_argument("--hours", type=int, default=36)
    n.add_argument("--max-per-feed", type=int, default=8)
    n.add_argument("--no-body", action="store_true", help="headlines+summaries only (fast)")
    n.add_argument("--cat")

    d = sub.add_parser("doctor", help="check every feed")
    d.add_argument("--sources", default="sources/news.yaml")

    pd_ = sub.add_parser("pdf", help="ingest PDFs from inbox")
    pd_.add_argument("--inbox", default="inbox/pdf")
    pd_.add_argument("--queue", default="out/manual_queue.json")
    pd_.add_argument("--out", default="out")

    q = sub.add_parser("queue-md", help="render manual queue as markdown")
    q.add_argument("--queue", default="out/manual_queue.json")

    c = sub.add_parser("corr", help="correlate two series")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--freq", default="M", choices=["D", "W", "M", "Q", "Y"])
    c.add_argument("--transform", default="pct_change", choices=["pct_change", "diff", "level"])
    c.add_argument("--lag", type=int, default=0)

    a = p.parse_args(argv)

    if a.cmd == "news":
        from .news import run

        stats = run(Path(a.sources), Path(a.out), a.hours, a.max_per_feed, not a.no_body, a.cat)
        print(json.dumps(stats))
    elif a.cmd == "doctor":
        from .news import doctor

        rows = doctor(Path(a.sources))
        for r in rows:
            print(f"{'OK ' if r['ok'] else 'ERR'} {r['cat']:<16} {r['name']:<34} {r['items']:>3} {r['err']}")
        bad = sum(not r["ok"] for r in rows)
        print(f"\n{len(rows) - bad}/{len(rows)} ok")
    elif a.cmd == "pdf":
        from .pdf_inbox import ingest_pdfs

        items = ingest_pdfs(Path(a.inbox), Path(a.queue))
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        (out / f"pdf_{day}.json").write_text(json.dumps({"items": items}, ensure_ascii=False, separators=(",", ":")))
        print(f"{len(items)} pdf -> {out}/pdf_{day}.json")
    elif a.cmd == "queue-md":
        from .queue import to_markdown

        qp = Path(a.queue)
        sys.stdout.write(to_markdown(json.loads(qp.read_text())) if qp.exists() else "Növbə faylı yoxdur.\n")
    elif a.cmd == "corr":
        from .data import correlate, load

        print(json.dumps(correlate(load(a.a), load(a.b), a.freq, a.transform, a.lag), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
