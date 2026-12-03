"""HTML -> clean text -> <=3 fact sentences + numbers. Zero LLM tokens."""
from __future__ import annotations

import hashlib
import re
import urllib.parse

from bs4 import BeautifulSoup

PAYWALL_MARKERS = (
    "subscribe to continue", "subscribe to read", "already a subscriber",
    "sign in to continue reading", "for subscribers only", "subscriber-only",
    "create a free account to continue", "to continue reading",
)
_DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg", "figure", "button"]
_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|cmpid|smid)")
NUM_RE = re.compile(
    r"(?<![\w.])(?:[$€£¥]\s?)?[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?"
    r"(?:\s?(?:%|percent|bps|basis points|trillion|billion|million|bn|mn|tn|k)\b|%)?",
    re.I,
)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“$€£])")
_WORD = re.compile(r"[a-z0-9]{4,}")


def canonical_url(url: str) -> str:
    p = urllib.parse.urlsplit(url.strip())
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k.lower())]
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, urllib.parse.urlencode(q), ""))


def item_id(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode()).hexdigest()[:12]


def html_to_text(html: str) -> str:
    try:  # trafilatura is better if present; optional, never required
        import trafilatura  # type: ignore

        t = trafilatura.extract(html, include_comments=False, include_tables=False)
        if t and len(t) > 200:
            return t
    except Exception:
        pass
    soup = BeautifulSoup(html, "lxml")
    for t in soup(_DROP_TAGS):
        t.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    paras = [p.get_text(" ", strip=True) for p in root.find_all(["p", "li"])]
    return "\n".join(p for p in paras if len(p) >= 40)


def strip_html(s: str) -> str:
    if "<" not in s:
        return " ".join(s.split())
    return " ".join(BeautifulSoup(s, "lxml").get_text(" ", strip=True).split())


def looks_paywalled(html: str, text: str) -> bool:
    low = html.lower()
    return len(text) < 600 and any(m in low for m in PAYWALL_MARKERS)


def extract_numbers(text: str, cap: int = 8) -> list[str]:
    out: list[str] = []
    for m in NUM_RE.finditer(text):
        v = m.group(0).strip()
        bare = v.replace(",", "")
        # skip lone small integers with no unit/currency (list markers, counts like "3")
        if bare.isdigit() and len(bare) < 2:
            continue
        if v not in out:
            out.append(v)
        if len(out) >= cap:
            break
    return out


def top_facts(title: str, text: str, k: int = 3, max_len: int = 220) -> list[str]:
    sents = [s.strip() for s in _SENT_SPLIT.split(" ".join(text.split())) if 30 <= len(s.strip()) <= 400]
    if not sents:
        return []
    tw = set(_WORD.findall(title.lower()))
    scored = []
    for i, s in enumerate(sents[:60]):
        score = 0.0
        if NUM_RE.search(s) and extract_numbers(s):
            score += 2
        score += len(tw & set(_WORD.findall(s.lower()))) * 0.7
        if i < 5:
            score += 1 - i * 0.15
        if len(s) > 300:
            score -= 1
        scored.append((score, i, s))
    best = sorted(scored, key=lambda x: (-x[0], x[1]))[:k]
    return [s if len(s) <= max_len else s[: max_len - 1].rstrip() + "…" for _, _, s in sorted(best, key=lambda x: x[1])]
