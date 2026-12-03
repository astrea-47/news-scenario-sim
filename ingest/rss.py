"""Minimal RSS 2.0 / Atom / RDF parser (lxml, no feedparser dependency)."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from lxml import etree


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text(el) -> str:
    return "".join(el.itertext()).strip()


def parse_date(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()
    dt = None
    try:
        dt = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_feed(xml: bytes) -> list[dict]:
    parser = etree.XMLParser(recover=True, resolve_entities=False, no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(xml, parser)
    except etree.XMLSyntaxError:
        return []
    if root is None:
        return []
    items = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        d: dict = {}
        for c in el:
            n = _local(c.tag)
            if n == "title":
                d["title"] = " ".join(_text(c).split())
            elif n == "link":
                href = c.get("href")
                if href:
                    if c.get("rel", "alternate") == "alternate":
                        d.setdefault("link", href.strip())
                elif c.text and c.text.strip():
                    d.setdefault("link", c.text.strip())
            elif n in ("pubDate", "published", "updated", "date"):
                d.setdefault("ts_raw", _text(c))
            elif n in ("description", "summary", "content", "encoded"):
                t = _text(c)
                if len(t) > len(d.get("summary", "")):
                    d["summary"] = t
        if d.get("title") and d.get("link"):
            d["ts"] = parse_date(d.pop("ts_raw", None))
            items.append(d)
    return items
