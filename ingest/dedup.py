"""Near-duplicate removal with 64-bit SimHash over word shingles."""
from __future__ import annotations

import hashlib
import re

_W = re.compile(r"[a-z0-9]+")


def simhash(text: str, n: int = 2) -> int:
    toks = _W.findall(text.lower())
    shingles = [" ".join(toks[i : i + n]) for i in range(max(1, len(toks) - n + 1))] or [""]
    v = [0] * 64
    for sh in shingles:
        h = int.from_bytes(hashlib.blake2b(sh.encode(), digest_size=8).digest(), "big")
        for b in range(64):
            v[b] += 1 if (h >> b) & 1 else -1
    return sum(1 << b for b in range(64) if v[b] > 0)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def dedup(items: list[dict], max_dist: int = 6) -> list[dict]:
    """Keep the richest item of each near-duplicate cluster (title-based)."""
    ranked = sorted(items, key=lambda x: (-len(x.get("facts", [])), -len(x.get("nums", []))))
    kept: list[tuple[int, str, dict]] = []
    for it in ranked:
        norm = " ".join(_W.findall(it["title"].lower()))
        h = simhash(it["title"])
        dup = next((k for k in kept if k[1] == norm or hamming(k[0], h) <= max_dist), None)
        if dup:
            dup[2].setdefault("also", []).append(it["src"])
            continue
        kept.append((h, norm, it))
    return [k[2] for k in kept]
