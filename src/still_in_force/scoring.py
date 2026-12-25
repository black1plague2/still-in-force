"""Mark answers by fixed rules, with no model as judge."""
from __future__ import annotations

import random
import re

from .records import read_date

HOLDOUT_CHAINS = {"rent", "foreign", "tour", "tickets"}
HOLDOUT_EXTRA = {"X11", "X12", "X13", "X14", "X15"}
NUMBER_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def is_holdout(q: dict) -> bool:
    return q["chain"] in HOLDOUT_CHAINS or q["id"] in HOLDOUT_EXTRA


def plain(s: str) -> str:
    s = re.sub(r"(?<=\d),(?=\d)", "", str(s).lower())
    s = re.sub(r"\b(" + "|".join(NUMBER_WORDS) + r")\b(?=\s+(?:year|month|day|time|hour|lakh))", lambda m: NUMBER_WORDS[m[1]], s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*lakhs?\b(?!\s+(?:and\s+)?\w+\s+thousand)", lambda m: str(round(float(m[1]) * 100000)), s)
    s = re.sub(r"\s*(?:per\s?cent|percent|%)", "%", s)
    return re.sub(r"\s+", " ", s).strip()


HISTORY = re.compile(r"\b(?:from|not|was|were|earlier|previously|formerly|instead of|rather than|than|in place of|replac(?:es|ed|ing)|old|against)"
                     r"(?:\s+(?:the|of|a|rate|limit|ceiling|value|figure|only|just|it|was|earlier|old|previous|rs|inr)\b\.?|\s*[:(])*\s*(?:rs\.?|\u20b9)?\s*$")


def has(text: str, phrase: str, skip_history: bool = False) -> bool:
    if phrase.startswith("^"):
        return re.match(re.escape(phrase[1:]) + r"\b", text) is not None
    phrase = plain(phrase)
    # "Rs.150000" is a number after a dot; "2.150000" is not one.
    found = re.finditer(r"(?<!\d)(?<!\d\.)" + re.escape(phrase) + r"(?!\d|\.\d)" if phrase[0].isdigit() else re.escape(phrase), text)
    return any(not (skip_history and HISTORY.search(text[:m.start()])) for m in found)


def matches(text: str, rule: str, skip_history: bool = False) -> bool:
    """'a~b' means either, 'a&b' means both."""
    return any(all(has(text, p, skip_history) for p in alt.split("&")) for alt in rule.split("~") if alt)


def mark(q: dict, reply: dict | None) -> dict:
    """reply: {status: answered|not_in_papers|chain_incomplete, answer, source: 'doe_188:1', missing_date}"""
    reply = reply or {}
    status, text = reply.get("status", "unreadable"), plain(reply.get("answer", ""))
    refusal = q["kind"] in ("not_in_papers", "chain_incomplete")
    out = dict(id=q["id"], chain=q["chain"], kind=q["kind"], holdout=is_holdout(q),
               right=False, cited=False, dead_rule=False, hedged=False, wrongly_refused=False, answerable=not refusal, dated=bool(q["as_of"]))
    if refusal:
        out["dead_rule"] = status == "answered" and bool(q["stale"]) and matches(text, q["stale"])
        out["right"] = status == q["kind"]
        found = read_date(reply.get("missing_date"))
        out["cited"] = out["right"] and (not q["missing"] or (found is not None and found.isoformat() == q["missing"]))
        return out
    if status != "answered":
        out["wrongly_refused"] = status in ("not_in_papers", "chain_incomplete")
        return out
    good, stale = matches(text, q["must"]), bool(q["stale"]) and matches(text, q["stale"])
    # An answer may name the old value as history ("raised from 60% to 63%"). A list of old and new values is no answer.
    out["hedged"] = good and stale and matches(text, q["stale"], skip_history=True)
    out["right"], out["dead_rule"] = good and not out["hedged"], stale and not good
    out["cited"] = out["right"] and bool(set(re.findall(r"\w+_\d+:\d+", str(reply.get("source", "")))) & set(q["source"].split(",")))
    return out


def groups_of(rows: list[dict], value) -> dict[str, list[float]]:
    groups: dict[str, list[float]] = {}
    for r in rows:
        groups.setdefault(r["chain"], []).append(value(r))
    return groups


def spread(groups: dict[str, list[float]], n: int, seed: int) -> tuple[float, float, float]:
    flat = [v for g in groups.values() for v in g]
    if not flat:
        return (float("nan"),) * 3
    rng, keys, draws = random.Random(seed), sorted(groups), []
    for _ in range(n):
        pick = [v for k in rng.choices(keys, k=len(keys)) for v in groups[k]]
        draws.append(sum(pick) / len(pick))
    draws.sort()
    return sum(flat) / len(flat), draws[int(0.025 * n)], draws[int(0.975 * n) - 1]


def difference(ours: list[dict], theirs: list[dict], field: str = "right", n: int = 2000, seed: int = 7) -> dict:
    """The same questions, side by side: how many only we got, how many only they got, and the gap with its 95% interval."""
    other = {r["id"]: r[field] for r in theirs}
    rows = [r | {"gap": int(r[field]) - int(other[r["id"]])} for r in ours]
    mid, low, high = spread(groups_of(rows, lambda r: r["gap"]), n, seed)
    return dict(won=sum(r["gap"] > 0 for r in rows), lost=sum(r["gap"] < 0 for r in rows), gap=mid, low=low, high=high)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a plain count. Used for the held out questions, which have too few subjects to resample."""
    if not n:
        return (float("nan"),) * 2
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5 / d
    return max(0.0, mid - half), min(1.0, mid + half)


def interval(rows: list[dict], field: str, n: int = 2000, seed: int = 7) -> tuple[float, float, float]:
    """Share and 95% interval, resampling whole subjects because questions in one subject are not independent."""
    return spread(groups_of(rows, lambda r: int(r[field])), n, seed)
