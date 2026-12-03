"""News pipeline: feeds -> items -> (body) -> facts -> dedup -> JSON + manual queue."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

from .compress import extract_numbers, html_to_text, item_id, looks_paywalled, strip_html, top_facts
from .dedup import dedup
from .http import Blocked, Fetcher
from .queue import ManualQueue
from .rss import parse_feed


def load_sources(path: Path) -> list[dict]:
    cfg = yaml.safe_load(path.read_text())
    out = []
    for cat, block in cfg["categories"].items():
        for s in block.get("feeds", []):
            if s.get("method", "rss") != "rss":
                continue
            out.append({"cat": cat, "prio": 2, "fetch_body": True, **s})
    return out


def _recent(ts: str | None, cutoff: datetime) -> bool:
    if ts is None:
        return True  # undated items kept; dedup + LLM filter handle noise
    return datetime.fromisoformat(ts) >= cutoff


def build_item(src: dict, raw: dict, body_text: str | None, status: str) -> dict:
    title = raw["title"]
    summary = strip_html(raw.get("summary", ""))
    text = body_text or summary
    return {
        "id": item_id(raw["link"]), "cat": src["cat"], "title": title,
        "facts": top_facts(title, text), "nums": extract_numbers(text),
        "src": src["name"], "url": raw["link"], "ts": raw.get("ts"), "status": status,
    }


def run(sources_path: Path, out_dir: Path, hours: int = 36, max_per_feed: int = 8, fetch_body: bool = True, only_cat: str | None = None) -> dict:
    f = Fetcher()
    q = ManualQueue()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items: list[dict] = []
    stats = {"feeds_ok": 0, "feeds_failed": 0, "items": 0, "bodies_ok": 0, "bodies_missing": 0}
    for src in load_sources(sources_path):
        if only_cat and src["cat"] != only_cat:
            continue
        try:
            raw_items = parse_feed(f.get(src["url"]).content)
            if not raw_items:
                raise ValueError("feed parsed but 0 items")
        except (Blocked, requests.RequestException, ValueError) as e:
            stats["feeds_failed"] += 1
            q.add("SOURCE_DOWN", src["cat"], src["name"], f"{type(e).__name__}: {e}", url=src["url"], prio=src["prio"])
            continue
        stats["feeds_ok"] += 1
        for raw in [r for r in raw_items if _recent(r.get("ts"), cutoff)][:max_per_feed]:
            body, status = None, "summary"
            if fetch_body and src.get("fetch_body", True):
                try:
                    r = f.get(raw["link"])
                    text = html_to_text(r.text)
                    if looks_paywalled(r.text, text):
                        raise Blocked("paywall")
                    if len(text) >= 400:
                        body, status = text, "full"
                        stats["bodies_ok"] += 1
                except (Blocked, requests.RequestException) as e:
                    stats["bodies_missing"] += 1
                    q.add("BODY_MISSING", src["cat"], src["name"], str(e), title=raw["title"], url=raw["link"], id=item_id(raw["link"]), prio=src["prio"])
            elif src.get("paid"):
                q.add("BODY_MISSING", src["cat"], src["name"], "paid source: body via PDF", title=raw["title"], url=raw["link"], id=item_id(raw["link"]), prio=src["prio"])
            items.append(build_item(src, raw, body, status))
    items = dedup(items)
    stats["items"] = len(items)
    out_dir.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    (out_dir / f"news_{day}.json").write_text(json.dumps({"stats": stats, "items": items}, ensure_ascii=False, separators=(",", ":")))
    q.save(out_dir)
    return stats


def doctor(sources_path: Path) -> list[dict]:
    """Check every feed once; no article bodies fetched."""
    f = Fetcher(min_interval=1.0)
    rows = []
    for src in load_sources(sources_path):
        try:
            n = len(parse_feed(f.get(src["url"]).content))
            rows.append({"cat": src["cat"], "name": src["name"], "ok": n > 0, "items": n, "err": ""})
        except Exception as e:  # report everything, crash nothing
            rows.append({"cat": src["cat"], "name": src["name"], "ok": False, "items": 0, "err": f"{type(e).__name__}: {e}"[:120]})
    return rows
