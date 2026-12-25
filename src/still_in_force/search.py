"""Plain BM25 over pages. Every method uses this same search, so differences come from what happens after it."""
from __future__ import annotations

import math
import re
from collections import Counter

STOP = set("a an the of to in on for is are was were be by with and or what which who how can does do did it this that "
           "at from as if when any many much long".split())


SHORT = {"cpc": "central pay commission", "da": "dearness allowance"}


def words(text: str) -> list[str]:
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    text = re.sub(r"\b(?:cpc|da)\b", lambda m: SHORT[m[0]], text)      # orders write these both ways
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z]+|\d+", text) if w not in STOP]


class PageSearch:
    def __init__(self, pages: dict[tuple[str, int], str], title: dict[str, str] | None = None, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b, self.title = k1, b, title or {}
        # A second page often never says what the order is about, so the order's title is searched with every page.
        self.tf = {k: Counter(words((title or {}).get(k[0], "") + "\n" + t)) for k, t in pages.items() if t.strip()}
        self.len = {k: sum(c.values()) for k, c in self.tf.items()}
        self.letters = {k: len(pages[k]) for k in self.tf}
        self.avg = sum(self.len.values()) / max(1, len(self.len))
        self.df = Counter(w for c in self.tf.values() for w in c)

    def top(self, query: str, k: int, allowed=None) -> list[tuple[str, int]]:
        n, scores = len(self.tf), {}
        for w in set(words(query)):
            if w not in self.df:
                continue
            idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
            for key, c in self.tf.items():
                if c[w] and (allowed is None or key[0] in allowed):
                    norm = c[w] + self.k1 * (1 - self.b + self.b * self.len[key] / self.avg)
                    scores[key] = scores.get(key, 0) + idf * c[w] * (self.k1 + 1) / norm
        return sorted(scores, key=lambda key: (-scores[key], key))[:k]
