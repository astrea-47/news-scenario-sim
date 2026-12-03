"""Ingest user-supplied PDFs (paywalled / blocked articles) into the same compressed schema.

File name stem must be the queue id (e.g. inbox/pdf/3f2a9c1b0d4e.pdf).
Unknown ids are still ingested, with title taken from the first PDF line.
Full PDF text never leaves this machine; only compressed facts are written.
"""
from __future__ import annotations

import json
from pathlib import Path

from pypdf import PdfReader

from .compress import extract_numbers, top_facts


def pdf_text(path: Path, max_pages: int = 15) -> str:
    r = PdfReader(str(path))
    return "\n".join((p.extract_text() or "") for p in r.pages[:max_pages])


def ingest_pdfs(inbox: Path, queue_path: Path | None) -> list[dict]:
    known = {}
    if queue_path and queue_path.exists():
        known = {e["id"]: e for e in json.loads(queue_path.read_text())["entries"] if e.get("id")}
    items = []
    for pdf in sorted(inbox.glob("*.pdf")):
        text = pdf_text(pdf)
        meta = known.get(pdf.stem, {})
        title = meta.get("title") or next((ln.strip() for ln in text.splitlines() if len(ln.strip()) > 20), pdf.stem)
        items.append({
            "id": pdf.stem, "cat": meta.get("cat", "unknown"), "title": title,
            "facts": top_facts(title, text), "nums": extract_numbers(text),
            "src": meta.get("src", "pdf"), "url": meta.get("url", ""), "ts": None, "status": "pdf",
        })
    return items
