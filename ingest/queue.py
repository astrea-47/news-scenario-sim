"""Manual queue: sources/articles the system could not collect.

Kinds:
  SOURCE_DOWN  - whole feed failed (blocked, 4xx/5xx, parse error)
  BODY_MISSING - headline known, article body blocked/paywalled -> user supplies PDF
The workflow posts this as a GitHub Issue so the user gets notified.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class ManualQueue:
    def __init__(self) -> None:
        self.entries: list[dict] = []

    def add(self, kind: str, cat: str, src: str, reason: str, title: str = "", url: str = "", id: str = "", prio: int = 2) -> None:
        self.entries.append({"id": id, "kind": kind, "cat": cat, "src": src, "title": title, "url": url, "reason": reason[:160], "prio": prio})

    def save(self, out_dir: Path) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / "manual_queue.json"
        p.write_text(json.dumps({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "entries": self.entries}, ensure_ascii=False, indent=1))
        return p


def to_markdown(queue: dict, limit: int = 30) -> str:
    entries = queue.get("entries", [])
    down = [e for e in entries if e["kind"] == "SOURCE_DOWN"]
    body = sorted((e for e in entries if e["kind"] == "BODY_MISSING"), key=lambda e: e.get("prio", 2))
    lines = [f"Yeniləndi: {queue.get('generated', '')}", ""]
    if down:
        lines += ["## Mənbə əlçatmazdır", "", "| Kateqoriya | Mənbə | Səbəb |", "|---|---|---|"]
        lines += [f"| {e['cat']} | {e['src']} | {e['reason']} |" for e in down]
        lines.append("")
    if body:
        lines += [
            "## Mətn lazımdır (PDF)",
            "",
            "PDF-i `inbox/pdf/<id>.pdf` adı ilə yerləşdir və ya Claude chat-ə əlavə et.",
            "",
            "| id | Kateqoriya | Mənbə | Başlıq |",
            "|---|---|---|---|",
        ]
        for e in body[:limit]:
            t = e["title"].replace("|", "/")
            lines.append(f"| `{e['id']}` | {e['cat']} | {e['src']} | [{t}]({e['url']}) |")
        if len(body) > limit:
            lines.append(f"\n+{len(body) - limit} əlavə qeyd `manual_queue.json`-dadır.")
    if not down and not body:
        lines.append("Növbə boşdur.")
    return "\n".join(lines) + "\n"
