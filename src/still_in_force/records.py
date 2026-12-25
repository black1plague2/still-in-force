"""Load order records and questions, and turn Patram's replies into order records."""
from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

from .ledger import ALL, AMEND, CLARIFY, EXTEND, REPLACE, UNCHANGED, WITHDRAW, Effect, Order, norm_number, para_key

ACTIONS = {REPLACE, AMEND, CLARIFY, EXTEND, WITHDRAW, UNCHANGED}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def psv(path) -> list[dict]:
    with open(path, encoding="utf8", newline="") as f:
        return list(csv.DictReader(f, delimiter="|", quoting=csv.QUOTE_NONE))


def topics(files_csv) -> dict[str, str]:
    with open(files_csv, encoding="utf8", newline="") as f:
        return {r["file"][:-4]: r["subject"] for r in csv.DictReader(f)}


def titles(files_csv) -> dict[str, str]:
    with open(files_csv, encoding="utf8", newline="") as f:
        return {r["file"][:-4]: r["title"] for r in csv.DictReader(f)}


def gold_orders(path, topic_of: dict[str, str], title_of: dict[str, str] = {}) -> list[Order]:
    out = []
    for r in psv(path):
        effects = []
        for part in filter(None, r["effects"].split(" + ")):
            action, number, dated, para = part.strip().split(";")
            effects.append(Effect(action, number, date.fromisoformat(dated) if dated else None, para))
        out.append(Order(r["id"], r["number"], date.fromisoformat(r["dated"]), effects,
                         date.fromisoformat(r["starts"]) if r["starts"] else None, topic_of.get(r["id"], ""), title_of.get(r["id"], "")))
    return out


def read_date(s) -> date | None:
    """Indian order dates: '15th June, 2021', '13.03.2018', '2021-06-15'. Day comes before month."""
    s = re.split(r"\bdated\b", str(s or ""), flags=re.I)[-1].strip()      # a file number before it can look like a date
    year = lambda y: y if y > 99 else 1900 + y if y > 40 else 2000 + y
    alone = r"(?<![\w/.-])"     # a day never starts inside a longer number or word
    ways = ((alone + r"(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
            (alone + r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4}|\d{2})\b", lambda m: date(year(int(m[3])), int(m[2]), int(m[1]))),
            (alone + r"(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:day\s+)?(?:of\s+)?([A-Za-z]{3})[a-z]*\.?,?\s*(\d{4}|\d{2}\b)", lambda m: date(year(int(m[3])), MONTHS[m[2].lower()], int(m[1]))),
            (r"\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", lambda m: date(int(m[3]), MONTHS[m[1].lower()], int(m[2]))))
    found = []
    for pattern, make in ways:
        if m := re.search(pattern, s):
            try:
                found.append((m.start(), make(m)))
            except (ValueError, KeyError):
                pass
    return min(found)[1] if found else None      # the one printed first


def read_json(reply: str):
    """The first JSON object in a model reply, or None. Models wrap it in fences or prose."""
    start = reply.find("{")
    while start >= 0:
        try:
            value, _ = json.JSONDecoder().raw_decode(reply[start:])
            return value
        except json.JSONDecodeError:
            start = reply.find("{", start + 1)
    return None


STAYS = re.compile(r"\bcontinue[sd]? to (?:be|apply|hold|remain)|\bremains? (?:the same|unchanged|in force|valid)|\bno change\b", re.I)
CHANGES = re.compile(r"supers|modif|amend|substitut|revis|enhanc|read as|replac|withdraw|done away|instead", re.I)
EVERYTHING = re.compile(r"\b(?:all|any|earlier|previous|prior|existing)\b[^.;]{0,60}\b(?:order|instruction|memorand|o\.?\s?m|guideline|circular)", re.I)


def possible(effects: list[Effect], own: date | None) -> list[Effect]:
    """Leave out what no order can do: change itself, change a later one, or change one it does not name."""
    return [e for e in effects if e.number == ALL or ((e.dated is None or own is None or e.dated < own)
                                                     and (e.dated or not re.search(r"even\s+n|^\W*$", e.number, re.I)))]


REFUSES = re.compile(r"""^(?:(?:yes|no)[\s,.:]+)*(?:i\ (?:don't|do\ not)\ know|unknown\b|not\ (?:in|found|stated|mentioned|specified|available)\b
    |(?:the|this|these)\ (?:\w+\ ){0,3}(?:pages?|documents?|orders?)\ (?:do|does)\ not\ (?:contain|mention|state|specify|provide|give|answer|say|show))
    |\bnot\ (?:stated|specified|mentioned|given|provided)\ (?:in|on)\ (?:the|this|these)\b""", re.I | re.X)


def read_answer(reply: str, after_words: bool = False) -> dict:
    """An answer in any of the forms we ask for, as {status, answer, source, missing_date}. Code decides the status, from what was found."""
    data = read_json(reply)
    if isinstance(data, dict) and "status" in data:
        return data
    if isinstance(data, dict):
        answer, source, missing = (str(data.get(k) or "").strip() for k in ("answer", "source", "missing_order_date"))
    else:
        text = re.split(r"^\W*answer\W*:\W*", reply.strip().replace("\u2019", "'"), flags=re.I | re.M)[-1].strip()
        if after_words:         # the copied words come first and the answer is the last line, with or without its name in front
            text = text.splitlines()[-1].strip() if text else ""
        labels = re.findall(r"\w+_\d+:\d+", text)
        source, missing = labels[-1] if labels else "", text if re.search(r"missing order", text, re.I) else ""
        answer = "" if missing else re.sub(r"\s*[\[(]?\w+_\d+:\d+[\])]?", "", text).strip()
    if REFUSES.search(answer.replace("\u2019", "'")):
        answer = ""
    found = read_date(missing)
    status = "answered" if answer else "chain_incomplete" if found or re.search(r"missing order", missing, re.I) else "not_in_papers"
    return dict(status=status, answer=answer, source=source, missing_date=found.isoformat() if found and not answer else "")


def effects_from(reply: str, page: int) -> list[Effect]:
    """Patram gives the exact words with each change. Where they say the opposite of the action, the words win."""
    data = read_json(reply) or {}
    out = []
    for e in data.get("changes") or []:
        if not isinstance(e, dict) or e.get("action") not in ACTIONS:
            continue
        paras = e.get("paragraphs") or [""]
        number, dated = str(e.get("order_number") or ""), read_date(e.get("order_date"))
        action, said = e["action"], str(e.get("words") or "")
        if STAYS.search(said) and not CHANGES.search(said):
            action = UNCHANGED
        everything = e.get("all_earlier_orders") is True and (not said or bool(EVERYTHING.search(said)))
        if everything:
            out.append(Effect(action, ALL, None, "", page, words=said))
        if number or dated or not everything:       # "that order and all others" names one order as well
            out += [Effect(action, number, dated, str(para or ""), page, words=said) for para in (paras if isinstance(paras, list) else [paras])]
    return out


NUMBER_THEN_DATE = re.compile(r"([\w().-]*\d[\w().-]*(?:\s?/\s?[\w().-]+)+(?:\s?\([A-Z]\))?)[\s*,]*(?:dated|dt\.?)\s*(?:the\s+)?([^\n;]{6,30})", re.I)
DATE = re.compile(r"\d{1,2}\s*(?:st|nd|rd|th)?\s*(?:[./-]\s*\d{1,2}\s*[./-]\s*\d{2,4}|(?:of\s+)?[A-Za-z]{3,9}\.?,?\s*\d{4})", re.I)
RATE_MOVES = re.compile(r"(?:enhanced|revised|increased|raised)\s+from\s+(?:(?:the\s+)?(?:existing|present|current)|\d+(?:\.\d+)?\s*%)", re.I)


def printed_action(dated: date, page: str) -> str | None:
    """What the page itself says is done to the order of this date, where the words leave no doubt; else None.
    "In supersession of ... dated X", "refer to ... dated X and say that the rate is enhanced from the existing", "... dated X stands withdrawn"."""
    for part in re.split(r"\n\s*\n", page):
        part = re.sub(r"[*_\s]+", " ", part)
        for m in DATE.finditer(part):
            if read_date(m[0]) != dated:
                continue
            before, after = part[:m.start()], part[m.end():]
            lead = re.search(r"\bin supers[ec]+ss?ion (?:of|to)\b((?:(?!\bin (?:continuation|partial|modification)\b|it has been decided|directed).)*)$", before, re.I)
            if lead and not re.search(r"\bpara", lead[1], re.I):
                return REPLACE
            if re.search(r"\brefer to\b(?:(?!\bpara).)*$", before, re.I) and re.match(r"(?:(?!\bdated\b).)*? to say that\b(?:(?!\bdated\b).)*", after, re.I) \
                    and RATE_MOVES.search(re.match(r"(?:(?!\bdated\b).)*", after, re.I)[0]):
                return REPLACE
            if done := re.match(r"[^.;]{0,60}?\b(?:is|are|stands?)\s+(?:hereby\s+)?(superseded|withdrawn)", after, re.I):
                if not re.search(r"\bpara[^.;]{0,80}$", before, re.I):
                    return REPLACE if done[1].lower() == "superseded" else WITHDRAW
    return None


def check_words(effects: list[Effect], page: str) -> list[Effect]:
    """The page was read separately, so it is a second witness for the number beside a date and for what is done to that order."""
    beside: dict[date, set[str]] = {}
    for m in NUMBER_THEN_DATE.finditer(re.sub(r"\*+", "", page)):
        if d := read_date(m[2]):
            beside.setdefault(d, set()).add(m[1])
    for e in effects:
        if e.number == ALL or not e.dated:
            continue
        near = beside.get(e.dated, set())
        if len(near) == 1 and norm_number(e.number) not in {norm_number(n) for n in near}:
            e.number = next(iter(near))         # the number printed beside this date, not one from elsewhere on the page
        if says := printed_action(e.dated, page):
            e.action, e.para, e.checked = says, "", True
    return effects


def merge_reads(a: list[Effect], b: list[Effect]) -> list[Effect]:
    """Two reads with different prompts. A line counts as agreed if both give the same link, or if the printed words settle it."""
    key = lambda e: (e.action, norm_number(e.number), e.dated, para_key(e.para))
    in_a, in_b = {key(e) for e in a}, {key(e) for e in b}
    sure = {key(e) for e in a + b if e.checked}
    out, seen = [], set()
    for e in a + b:
        if key(e) in seen:
            continue
        seen.add(key(e))
        e.agreed = key(e) in sure or key(e) in in_a and key(e) in in_b
        out.append(e)
    return out
