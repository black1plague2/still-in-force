"""The app: ask a question, get the rule that applies on a day, with the page and the orders that changed it.

  python app/server.py            then open http://127.0.0.1:8321
  python app/server.py first      save Patram's answers to the first questions in app/first, so they work with no GPU

With saved Patram pages in runs/ it uses what Patram read. The first questions are answered from app/first; any other
question needs PATRAM_URL. With no saved pages at all it shows a few answers written by hand and says so on every
screen. The ledger is the real one in every case.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import threading
import time
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
from run import ONE_AT_A_TIME, Run  # noqa: E402
from still_in_force import prompts  # noqa: E402
from still_in_force.ledger import AMEND, BLANKET, ENDS, MISSING, REPLACE, UNCHANGED, WITHDRAW, Ledger, cited_number, norm_number  # noqa: E402
from still_in_force.methods import ask  # noqa: E402
from still_in_force.model import NotSaved, short  # noqa: E402
from still_in_force.records import gold_orders, read_date, read_json, titles, topics  # noqa: E402
from still_in_force.search import PageSearch  # noqa: E402

LONGEST_CHAIN, MAX_BYTES, MAX_PAGES, MAX_FILES = 8, 20_000_000, 60, 10
PICTURES = ROOT / "data/work/pictures"
STAND_IN = json.loads((Path(__file__).parent / "stand_in.json").read_text(encoding="utf8"))
FIRST = Path(__file__).parent / "first"      # Patram's own answers to the first questions, one for each stretch between orders
same = lambda s: re.sub(r"\W+", " ", str(s).lower()).strip()


class Desk:
    """One set of orders and everything needed to answer from it."""

    def __init__(self, run: Run, book: Ledger, title: dict[str, str], pages: dict | None = None, undated=()):
        self.run, self.book, self.title, self.pages, self.undated = run, book, title, pages, list(undated)
        self.search = PageSearch(pages, run.title) if pages else None
        self.first: dict[str, list] = {}
        self.known: dict[str, str] = {}       # questions of our own test, whose replies are saved
        self.offer: list[str] = []            # the ones offered when Patram is not running

    # ---- answers ----
    def answer(self, question: str, on: date, today: date) -> dict:
        if self.pages is None:
            said = self.saved_answer(question, on)
        else:
            said = self.first_answer(question, on) or self.ask(question, on, today)
        return self.dress(said, on) | {"question": question, "on": on.isoformat(), "stand_in": self.pages is None}

    def ask(self, question: str, on: date, today: date) -> dict:
        known = self.known.get(same(question))
        if known is None and not self.run.model.url:       # nobody asked this before and Patram is not running, so say so at once
            raise NotSaved(question)
        return ask("ledger", dict(id=known or "app", question=question, as_of="" if known and on == today else on.isoformat()), self.pages, self.search, self.book, self.run.model, today, picture=self.run.picture)

    def near(self, question: str) -> list[str]:
        """Saved questions that share the most words with this one."""
        words = lambda s: {w for w in same(s).split() if len(w) > 3 and w not in ("what", "does", "much", "many", "today", "official", "employee")}
        everyday = {"price", "limit", "cost", "rate", "most", "maximum", "monthly", "highest"}      # "laptop" says more than "limit"
        want = words(question) - everyday or words(question)
        rare = {w: 1 / sum(w in words(q) for q in self.offer) for w in want if any(w in words(q) for q in self.offer)}
        close = sorted(self.offer, key=lambda q: (-sum(rare.get(w, 0) for w in words(q)), -SequenceMatcher(None, same(q), same(question)).ratio()))
        return [q for q in close if want & words(q)][:4]

    def first_answer(self, question: str, on: date) -> dict | None:
        stretches = [s for s in self.first.get(same(question), []) if date.fromisoformat(s["from"]) <= on]
        return dict(stretches[-1]["said"]) if stretches else None

    def stretches(self, question: str) -> list[date]:
        """The days on which the answer can change: every start of an order joined to the pages this question finds."""
        docs = {d for d, _ in self.search.top(question, 14)}
        docs |= {s["doc"] for d in list(docs) if d in self.book.orders for s in self.chain(d, date.max)[0]}
        days = {self.book.orders[d].in_effect_from for d in docs if d in self.book.orders}
        days |= {k.effect.dated for k in self.book.missing() if k.source in docs and k.effect.dated}
        return [min(days) - timedelta(1), *sorted(days)] if days else []

    def mark(self, question: str, on: date, today: date) -> list[float] | None:
        """Where the paragraph is. A second question to Patram, so the answer never waits for it."""
        if self.pages is None:
            return self.saved_answer(question, on).get("mark")
        said = self.first_answer(question, on) or self.ask(question, on, today)
        if said.get("status") != "answered":
            return None
        return said.get("mark") or ("mark" not in said and self.place(question, said)) or self.printed(said)

    def printed(self, said: dict) -> list[float] | None:
        """The paragraph that holds the figure in the answer, on pages with text inside. Only when the figure is there once."""
        m = re.fullmatch(r"\[?(\w+):(\d+)\]?", str(said.get("source") or "").strip())
        figures = re.findall(r"\d[\d,]{2,}\d|\d+%", said.get("answer", ""))
        if not m or not figures or not (pdf := self.run.pdfs / f"{m[1]}.pdf").exists():
            return None
        return next((s for figure in reversed(figures) if (s := self.spot(m[1], int(m[2]), figure))), None)     # "from 483% to 497%": the new one comes last

    def spot(self, doc: str, page: int, words: str) -> list[float] | None:
        """The numbered paragraph around some words, as parts of the page height. Only when a page has text inside and holds the words once."""
        if not (pdf := self.run.pdfs / f"{doc}.pdf").exists():
            return None
        import fitz
        with ONE_AT_A_TIME, fitz.open(pdf) as f:
            p = f[page - 1]
            hits, tall = p.search_for(words), p.rect.height
            if len(hits) != 1:
                return None
            lines = {}
            for w in p.get_text("words"):
                lines.setdefault(round((w[1] + w[3]) / 2 / 4), []).append(w)       # words at the same height are one line
        rows = [(min(w[1] for w in ws), max(w[3] for w in ws), min(ws)[4]) for _, ws in sorted(lines.items())]
        starts = [i for i, r in enumerate(rows) if re.fullmatch(r"\(?(?:\d{1,2}|[a-z]|[ivx]+)[.)]+", r[2])]
        here = min(range(len(rows)), key=lambda i: abs((rows[i][0] + rows[i][1]) / 2 - (hits[0].y0 + hits[0].y1) / 2))
        first = max((i for i in starts if i <= here), default=here)
        last = min((i for i in starts if i > here), default=len(rows)) - 1
        while last > here and rows[last][0] - rows[last - 1][1] > 14:       # a gap ends the paragraph
            last -= 1
        if rows[last][1] - rows[first][0] > 0.4 * tall:
            first = last = here
        return [round(max(0.0, rows[first][0] / tall - 0.006), 3), round(min(1.0, rows[last][1] / tall + 0.006), 3)]

    def place(self, question: str, said: dict) -> list[float] | None:
        """Where the paragraph sits on the page, as parts of the page height. No mark is better than a wrong one."""
        m = re.fullmatch(r"\[?(\w+):(\d+)\]?", str(said.get("source") or "").strip())
        if not m or (m[1], int(m[2])) not in self.pages:
            return None
        doc, page = m[1], int(m[2])
        prompt = prompts.PLACE.format(question=question, answer=said.get("answer", ""))
        try:
            found = read_json(self.run.model.ask(prompt, self.run.picture(doc, page), 120, f"place {doc}:{page}")) or {}
            top, bottom = float(found["top"]) / 1000, float(found["bottom"]) / 1000
        except (NotSaved, OSError, KeyError, TypeError, ValueError):
            return None
        if not (0 <= top < bottom <= 1 and bottom - top <= 0.6):
            return None
        # The words must be on the page as Patram read it, or the place is a guess.
        first = same(found.get("first_words", ""))
        if len(first) < 8 or first not in same(self.pages[doc, page]):
            return None
        import fitz
        with ONE_AT_A_TIME, fitz.open(self.run.pdfs / f"{doc}.pdf") as pdf:     # a page with text inside gives the exact start
            p = pdf[page - 1]
            hits = p.search_for(str(found["first_words"]))
            if len(hits) == 1:
                exact = hits[0].y0 / p.rect.height
                top, bottom = exact, min(1.0, exact + bottom - top)
        return [round(max(0.0, top - 0.004), 3), round(min(1.0, bottom + 0.004), 3)]

    def saved_answer(self, question: str, on: date) -> dict:
        entry = next((e for e in STAND_IN["questions"] if same(e["question"]) == same(question)), None)
        if not entry:
            near = sorted(STAND_IN["questions"], key=lambda e: -SequenceMatcher(None, same(e["question"]), same(question)).ratio())
            return {"status": "not_connected", "suggestions": [e["question"] for e in near[:3]]}
        if "refuse" in entry:
            return dict(entry["refuse"])
        begun = [a for a in entry["answers"] if self.book.orders[a["doc"]].in_effect_from <= on]
        for a in reversed(begun):
            s = self.book.standing(a["doc"], on=on)
            if s.perhaps_replaced_by_missing:
                gap = s.perhaps_replaced_by_missing[-1]
                return {"status": "chain_incomplete", "missing_date": gap.effect.dated.isoformat(), "missing_number": gap.effect.number,
                        "cited_in": {"doc": gap.source, "page": gap.effect.page}, "last_known": a}
            if s.in_force:
                return {"status": "answered", **a, "source": f"{a['doc']}:{a['page']}"}
        first = entry["answers"][0]["doc"]
        older = [k for k in self.book.links if k.source == first and k.state == MISSING and k.effect.action == REPLACE and k.effect.dated and k.effect.dated <= on]
        if older:
            k = max(older, key=lambda k: k.effect.dated)
            return {"status": "chain_incomplete", "missing_date": k.effect.dated.isoformat(), "missing_number": k.effect.number,
                    "cited_in": {"doc": first, "page": k.effect.page}}
        return {"status": "not_in_papers"}

    def dress(self, said: dict, on: date) -> dict:
        """Add the stamp, the order's details, the chain and the warnings."""
        status = said.get("status")
        out = dict(status=status if status in ("answered", "not_in_papers", "chain_incomplete", "not_connected") else "unreadable",
                   answer=str(said.get("answer") or ""), stamp=None, source=None, last_known=None, chain=[], hidden=0,
                   missing=[], warnings=[], suggestions=said.get("suggestions", []))
        m = re.fullmatch(r"\[?(\w+):(\d+)\]?", str(said.get("source") or "").strip())
        doc = m[1] if m else None
        if out["status"] == "answered":
            if doc in self.undated:
                return out | {"status": "undated", "answer": "", "source": {"doc": doc, "page": int(m[2]), "title": self.title.get(doc, ""), "mark": None},
                              "warnings": [f"Page {m[2]} of this file deals with the question, but the date of the order could not be read. So we cannot say if it applied on that day."]}
            if doc not in self.book.orders:
                # Never show an answer without the page that proves it.
                return out | {"status": "unreadable", "answer": "", "warnings": ["An answer came back without a page that can be checked, so it is not shown."]}
            s = self.book.standing(doc, on=on)
            out["source"] = self.card(doc) | {"page": int(m[2]), "mark": said.get("mark")}
            out["warnings"] = list(dict.fromkeys(self.name_orders(w) for w in s.warnings))
            if self.pages and "[unreadable]" in self.pages.get((doc, int(m[2])), ""):
                out["warnings"].append("Patram could not read some words on this page. Check the picture.")
            if self.book.orders[doc].bundle_from and int(m[2]) >= self.book.orders[doc].bundle_from:
                out["warnings"].append("This page is a copy of another order inside the same file. Its own date is not known, so check it.")
            out["stamp"] = self.stamp(doc, s, on)
            if out["stamp"]["kind"] == "not_sure" and s.maybe_replaced_by:
                last = max(s.maybe_replaced_by, key=lambda k: self.book.orders[k.source].in_effect_from)
                out["later"] = self.card(last.source) | {"page": last.effect.page, "mark": self.spot(last.source, last.effect.page, "supersession")}
            out["chain"], out["hidden"] = self.chain(doc, on, [k.source for k in s.maybe_replaced_by])
        else:
            cited = said.get("cited_in") or {}
            if (when := read_date(said.get("missing_date"))):
                named = [k for k in self.book.missing() if k.effect.dated == when and k.effect.action != UNCHANGED]
                near = {doc} | {s["doc"] for s in self.chain(doc, on)[0]} if doc in self.book.orders else set()
                if not cited and (k := next((k for k in named if k.source in near), None)):       # which paper here names the missing one
                    cited = {"doc": k.source, "page": k.effect.page}
                    said = said | {"missing_number": cited_number(self.book.orders[k.source], k.effect)}
                out["missing"] = [{"number": said.get("missing_number") or "", "dated": when.isoformat(), "cited_in": cited or None}]
            if (last := said.get("last_known")):
                out["last_known"] = self.card(last["doc"]) | {"page": last["page"], "answer": last["answer"], "mark": last.get("mark")}
            if (start := (last or cited or {}).get("doc")) in self.book.orders:
                out["chain"], out["hidden"] = self.chain(start, on)
        return out

    def stamp(self, doc: str, s, on: date) -> dict:
        if not s.in_force:
            by = s.changed_by[-1] if s.changed_by else (s.ended_with or [None])[0]
            return {"kind": "replaced", "on": self.book.orders[by.source].in_effect_from.isoformat() if by else None}
        later = [k for k in self.book.links if k.target == doc and k.effect.action in ("replace", "withdraw") and not k.effect.para
                 and self.book.orders[k.source].in_effect_from > on]
        if later:
            return {"kind": "in_force_then", "until": min(self.book.orders[k.source].in_effect_from for k in later).isoformat()}
        if s.maybe_replaced_by or s.perhaps_replaced_by_missing:
            return {"kind": "not_sure"}         # something may have ended it, and the ledger could not make certain
        part = [k for k in self.book.links if k.target == doc and (k.effect.action == AMEND or k.effect.action in ENDS and k.effect.para)]
        after = [self.book.orders[k.source].in_effect_from for k in part if self.book.orders[k.source].in_effect_from > on]
        changed = {"part_changed_on": min(after).isoformat()} if after else {}      # a part of it was changed later than the day asked about
        if any(k in s.see_also + s.changed_by for k in part):
            return {"kind": "changed_in_part"} | changed
        return {"kind": "in_force"} | changed

    # ---- the timeline ----
    def card(self, doc: str) -> dict:
        o = self.book.orders[doc]
        return {"doc": doc, "number": o.number, "dated": o.dated.isoformat(), "starts": o.starts.isoformat() if o.starts else None, "title": self.title.get(doc, "")}

    def chain(self, doc: str, on: date, check=()) -> tuple[list[dict], int]:
        """Every order joined to this one by a change, oldest first, with what each one did."""
        links = [k for k in self.book.links if k.effect.action != UNCHANGED]
        seen, queue = [doc], [doc]
        while queue:
            cur = queue.pop(0)
            for k in links:
                for a, b in ((k.source, k.target), (k.target, k.source)):
                    if a == cur and b and b not in seen:
                        seen.append(b); queue.append(b)
        seen = list(dict.fromkeys([doc, *check, *seen]))        # the later orders we ask the reader to check are always shown
        order = lambda d: (self.book.orders[d].dated, d)
        everyone = sorted(seen, key=order)
        near = set(seen[:LONGEST_CHAIN])     # nearest to the answer first
        shown = [d for d in everyone if d in near]
        steps = []
        for d in shown:
            did = [dict(action=k.effect.action, paragraph=k.effect.para, to=k.target, to_dated=k.effect.dated.isoformat() if k.effect.dated else None,
                        to_number=k.effect.number, in_papers=k.state != MISSING, verified=k.verified, reason=self.reason(k))
                   for k in links if k.source == d]
            s = self.book.standing(d, on=on)
            state = "not_yet" if self.book.orders[d].in_effect_from > on else "replaced" if not s.in_force else "unsure" if s.perhaps_replaced_by_missing or s.maybe_replaced_by else "stands"
            steps.append(self.card(d) | dict(did=did, state=state, answer_here=d == doc, page=1))
        return steps, len(everyone) - len(shown)

    def wanted(self) -> list[dict]:
        """Orders that others name but nobody here has. While one is missing, some days cannot be answered, and we say which."""
        found: dict[tuple, dict] = {}
        for k in self.book.missing():
            if k.effect.action == UNCHANGED or not k.effect.dated:
                continue
            number = cited_number(self.book.orders[k.source], k.effect)
            row = found.setdefault((norm_number(number), k.effect.dated), dict(number=number, dated=k.effect.dated.isoformat(), cited_by=[], until=None, ended=True))
            row["cited_by"].append(self.card(k.source) | dict(action=k.effect.action, paragraph=k.effect.para, page=k.effect.page))
            if k.effect.action in (REPLACE, WITHDRAW) and not k.effect.para:     # the rule is unknown from its date until this order began
                start = self.book.orders[k.source].in_effect_from.isoformat()
                row["until"] = min(row["until"] or start, start)
            else:
                row["ended"] = False       # it is still at work, and its text is not here
        rows = [r | {"ended": r["until"] is not None} for r in found.values()]
        return sorted(rows, key=lambda r: (r["ended"], [-int(x) for x in r["dated"].split("-")]))

    @staticmethod
    def reason(k) -> str:
        if k.verified:
            return ""
        if k.state == BLANKET:
            return "It says it replaces all earlier orders without naming them."
        return {"number differs": "The order number it gives does not match. The date does, so we joined them.",
                "ambiguous": "More than one order fits the number and date it gives.",
                "missing": "The order it names is not in these papers."}.get(k.state, "Patram read this link in two different ways.")

    def name_orders(self, text: str) -> str:
        text = re.sub(r"^link from (\w+) is not verified \(.*\)$", r"We could not make certain what \1 changed here", text)
        text = re.sub(r"\b(?:doe|own)_\d+\b", lambda m: f"the order of {self.book.orders[m[0]].dated:%d %b %Y}".replace("of 0", "of ")
                      if m[0] in self.book.orders else m[0], text)
        return text[:1].upper() + text[1:].rstrip(".") + "."


# ---- which desk ----
def patram_pages_saved() -> bool:
    return any((ROOT / "runs").glob("text-*/*.txt"))


def keep_apart(model, folder: Path):
    """The same reader, but what the app asks is saved outside runs/. That folder holds the results and is published."""
    model = copy.copy(model)
    model.saved = folder / "replies.jsonl"
    return model


@lru_cache(1)
def main_desk() -> Desk:
    run = Run()
    run.unpack()        # a fresh copy holds Patram's replies in one file; without this it would show the hand written answers
    run.model = keep_apart(run.model, ROOT / "data/work/app")
    files = ROOT / "data/orders_files.csv"
    if not patram_pages_saved():
        return Desk(run, Ledger(gold_orders(ROOT / "eval/gold_orders.psv", topics(files), titles(files))), titles(files))
    pages, (orders, undated) = run.pages(), run.orders()
    desk = Desk(run, Ledger(orders), titles(files), pages, undated)
    if (FIRST / "answers.json").exists():
        desk.first = json.loads((FIRST / "answers.json").read_text(encoding="utf8"))
    opened = [q for q in run.questions(False) if not q["as_of"]]
    desk.known = {same(q["question"]): q["id"] for q in run.questions(True) + opened if not q["as_of"]}
    desk.offer = [e["question"] for e in STAND_IN["questions"]] + [q["question"] for q in opened]
    return desk


def save_first():
    """Ask Patram the first questions once for every stretch of time, and keep the answers and their pages."""
    desk, out, days = main_desk(), {}, 0
    if desk.pages is None:
        sys.exit("Patram has not read the pages yet, so there is nothing to save.")
    for e in STAND_IN["questions"]:
        rows = out[same(e["question"])] = []
        for on in desk.stretches(e["question"]):
            said = desk.ask(e["question"], on, date.today())
            said["mark"] = desk.place(e["question"], said) if said.get("status") == "answered" else None
            rows.append({"from": on.isoformat(), "said": said}); days += 1
            if m := re.search(r"(\w+):(\d+)", str(said.get("source") or "")):
                picture = FIRST / f"{m[1]}_{m[2]}.jpg"
                if (desk.run.pdfs / f"{m[1]}.pdf").exists():
                    FIRST.mkdir(exist_ok=True)
                    picture.write_bytes(draw(str(desk.run.pdfs / f"{m[1]}.pdf"), int(m[2]), 1200))
    FIRST.mkdir(exist_ok=True)
    (FIRST / "answers.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    print(f"{len(out)} questions, {days} answers saved in app/first")


jobs: dict[str, dict] = {}


def desk_for(papers: str) -> Desk:
    if not papers:
        return main_desk()
    job = jobs.get(papers)
    if not job or not job.get("desk"):
        raise HTTPException(404, "These papers are not here any more. Add them again.")
    return job["desk"]


def info():
    d = main_desk()
    counts = json.loads((ROOT / "data/page_counts.json").read_text(encoding="utf8"))
    return dict(stand_in=d.pages is None, note=STAND_IN["note"] if d.pages is None else "", today=date.today().isoformat(), orders=len(counts),
                pages=sum(counts.values()), questions=[e["question"] for e in STAND_IN["questions"]],
                hero={k: d.card(v["doc"]) | v for k, v in STAND_IN["hero"].items()} if all(v["doc"] in d.book.orders for v in STAND_IN["hero"].values()) else None)


reader = dict(asking=0, replied=0.0)      # what we know about the reader without waking it


@contextmanager
def asking():
    reader["asking"] += 1
    try:
        yield
        reader["replied"] = time.time()
    finally:
        reader["asking"] -= 1


def patram(rehearse: str = ""):
    """Is the reader connected, awake, starting or asleep? A server far away costs money while awake, so opening the
    page never calls it; only a real question does. Minutes are measured from real starts, or left out."""
    model, took = main_desk().run.model, []
    for f in (ROOT / "runs").glob("server_*.json"):
        took.append(json.loads(f.read_text(encoding="utf8"))["seconds_to_ready"])
    minutes = max(1, round(sorted(took)[len(took) // 2] / 60)) if took else None
    if rehearse in ("waking", "asleep") and main_desk().pages is None:
        return {"state": rehearse, "minutes": minutes}
    if not model.url:
        return {"state": "not_connected", "minutes": None}
    if not re.match(r"https?://(127\.0\.0\.1|localhost)\b", model.url):
        awake = time.time() - reader["replied"] < 600
        return {"state": "ready" if awake else "waking" if reader["asking"] else "asleep", "minutes": minutes}
    try:
        req = urllib.request.Request(model.url.rstrip("/") + "/health", headers=model.headers())
        with urllib.request.urlopen(req, timeout=3):
            return {"state": "ready", "minutes": minutes}
    except OSError:
        return {"state": "waking", "minutes": minutes}


def checked(q: str, on: str) -> tuple[str, date]:
    if not 3 <= len(q.strip()) <= 400:
        raise HTTPException(400, "Write a question of 3 to 400 letters.")
    try:
        return q.strip(), date.fromisoformat(on) if on else date.today()
    except ValueError:
        raise HTTPException(400, "That is not a date we can read.")


def mark(q: str = "", on: str = "", papers: str = ""):
    q, on = checked(q, on)
    try:
        with asking():
            return {"mark": desk_for(papers).mark(q, on, date.today())}
    except (NotSaved, OSError):
        return {"mark": None}


def wanted(papers: str = ""):
    desk = desk_for(papers)
    return {"stand_in": desk.pages is None, "orders": desk.wanted()}


def answer(q: str = "", on: str = "", papers: str = "", rehearse: str = ""):
    q, on = checked(q, on)
    if rehearse == "failed" and main_desk().pages is None:
        raise HTTPException(503, "Patram did not reply. Your question is still here, so you can try again.")
    desk = desk_for(papers)
    try:
        with asking():
            return desk.answer(q, on, date.today())
    except NotSaved:
        near = desk.near(q)
        return desk.dress({"status": "not_connected", "suggestions": near or [e["question"] for e in STAND_IN["questions"][:3]]}, date.today()) | {
            "question": q, "on": on.isoformat(), "stand_in": False, "near": bool(near)}
    except OSError:
        raise HTTPException(503, "Patram did not reply. Your question is still here, so you can try again.")


@lru_cache(64)
def draw(pdf: str, page: int, width: int) -> bytes:
    """A big scan can take seconds to draw, so each picture is drawn once and kept on disk next to the other working files."""
    import fitz
    kept = PICTURES / f"{Path(pdf).parent.parent.name}_{Path(pdf).stem}_{page}_{width}.jpg"
    if kept.exists():
        return kept.read_bytes()
    with ONE_AT_A_TIME, fitz.open(pdf) as f:
        if not 1 <= page <= len(f):
            raise HTTPException(404, "There is no such page.")
        p = f[page - 1]
        s = width / p.rect.width
        picture = p.get_pixmap(matrix=fitz.Matrix(s, s)).tobytes("jpg", jpg_quality=82)
    kept.parent.mkdir(parents=True, exist_ok=True)
    part = kept.with_suffix(f".{threading.get_ident()}.part")
    part.write_bytes(picture)
    part.replace(kept)
    return picture


def draw_ahead():
    """The pages of the first questions, so the first click never waits."""
    for e in STAND_IN["questions"]:
        for a in e.get("answers", []) + ([e["refuse"]["cited_in"]] if e.get("refuse", {}).get("cited_in") else []):
            pdf = main_desk().run.pdfs / f"{a['doc']}.pdf"
            if pdf.exists():
                draw(str(pdf), a["page"], 1200)


def page_picture(doc: str, page: int, w: int = 1000, papers: str = ""):
    if not re.fullmatch(r"(doe|own)_\d{3}", doc):
        raise HTTPException(404, "There is no such page.")
    pdf, kept = desk_for(papers).run.pdfs / f"{doc}.pdf", FIRST / f"{doc}_{page}.jpg"
    if not papers and not pdf.exists() and kept.exists():       # a copy of the project without the order files still has these pages
        return Response(kept.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})
    if not pdf.exists():
        raise HTTPException(404, "There is no such page.")
    return Response(draw(str(pdf), page, min(1600, max(200, round(w / 200) * 200))), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


# ---- a person's own orders ----
def add_orders(files: list[tuple[str, bytes]], rehearse: str = ""):
    import fitz
    if not 0 < len(files) <= MAX_FILES:
        raise HTTPException(400, f"Add between 1 and {MAX_FILES} files.")
    connected, pretend = bool(main_desk().run.model.url), rehearse == "reading" and main_desk().pages is None
    if not connected and not pretend:
        raise HTTPException(503, "Patram is not connected on this computer yet, so new orders cannot be read.")
    job_id, listed, total = uuid.uuid4().hex[:12], [], 0
    folder = ROOT / "data/work/uploads" / job_id / "pdfs"
    for name, data in files:
        row = dict(name=Path(name).name[:120], doc=None, pages=0, read=0, problem="")
        listed.append(row)
        if len(data) > MAX_BYTES:
            row["problem"] = "This file is over 20 MB."
            continue
        try:
            with ONE_AT_A_TIME, fitz.open(stream=data, filetype="pdf") as pdf:
                row["pages"] = 0 if pdf.needs_pass else len(pdf)
                locked = pdf.needs_pass
        except Exception:
            row["problem"] = "This is not a PDF we can open."
            continue
        if locked:
            row["problem"] = "This file needs a password."
        elif total + row["pages"] > MAX_PAGES:
            row["problem"] = f"Together the files are over {MAX_PAGES} pages."
        else:
            total += row["pages"]
            row["doc"] = f"own_{len(listed):03d}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{row['doc']}.pdf").write_bytes(data)
    jobs[job_id] = dict(state="reading" if total else "failed", files=listed, message="" if total else "None of these files could be read.")
    if total:
        threading.Thread(target=pretend_to_read if pretend else read_orders, args=(jobs[job_id], folder), daemon=True).start()
    return {"papers": job_id} | public(jobs[job_id])


def public(job: dict) -> dict:
    return {k: v for k, v in job.items() if k != "desk"}


def pretend_to_read(job: dict, folder: Path):
    """Only for checking the screens. Nothing is read and no answer is made up."""
    for row in [r for r in job["files"] if r["doc"]]:
        for _ in range(row["pages"]):
            time.sleep(0.8)
            row["read"] += 1
    job.update(state="failed", message="This was only a rehearsal of the screen. Patram has not read these pages.")


def read_orders(job: dict, folder: Path):
    good = {r["doc"]: r for r in job["files"] if r["doc"]}
    try:
        run = Run(root=folder.parent, pdfs=folder, topic={d: "Your papers" for d in good}, model=keep_apart(main_desk().run.model, folder.parent))
        kept, done = folder.parent / "runs", threading.Event()

        def watch():
            while not done.wait(0.5):
                for d, r in good.items():
                    r["read"] = len(list(kept.glob(f"text-*/{d}_*.txt")))
                if all(r["read"] >= r["pages"] for r in good.values()):
                    linked = len({f.stem.rsplit("_", 1)[0] for f in kept.glob(f"changes_a-{short(prompts.CHANGES_B)}/*.txt")})
                    job["message"] = f"All pages are read. Now finding what each order changes: {linked} of {len(good)} done."
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            with asking():
                pages, (orders, undated) = run.pages(), run.orders()
        finally:
            done.set()
            watcher.join()
        for d, r in good.items():
            r["read"] = r["pages"]
            if d in undated:
                r["problem"] = "Patram could not read a date on this order, so it is left out of the timeline."
            elif not any(t.strip() for (x, _), t in pages.items() if x == d):
                r["problem"] = "Patram could not read this file."
        job["desk"] = Desk(run, Ledger(orders), {d: r["name"] for d, r in good.items()}, pages, undated)
        job.update(state="done" if orders else "failed", message="" if orders else "No order with a date could be read.")
    except Exception as e:      # the person must hear about it, whatever it was
        print("reading failed:", repr(e), flush=True)
        job.update(state="failed", message="Patram stopped while reading. Add the files again to try once more.")


def reading(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "These papers are not here any more. Add them again.")
    return {"papers": job_id} | public(jobs[job_id])


# ---- the web part ----
def get(work):
    """Address and query become plain arguments; slow work stays off the main loop."""
    async def route(request: Request):
        known = work.__code__.co_varnames[:work.__code__.co_argcount]
        given = {k: v for k, v in (dict(request.query_params) | request.path_params).items() if k in known}
        if not str(given.get("w", "0")).isdigit():
            given.pop("w")
        given |= {k: int(given[k]) for k in ("w",) if k in given}
        out = await run_in_threadpool(lambda: work(**given))
        return out if isinstance(out, Response) else JSONResponse(out)
    return route


async def upload(request: Request):
    if int(request.headers.get("content-length") or 0) > MAX_FILES * MAX_BYTES:
        raise HTTPException(413, "These files are too large together.")
    async with request.form(max_files=MAX_FILES) as form:
        files = [(f.filename or "order.pdf", await f.read(MAX_BYTES + 1)) for f in form.getlist("files") if hasattr(f, "read")]
    return JSONResponse(await run_in_threadpool(add_orders, files, request.query_params.get("rehearse", "")))


async def say_problem(_, e: HTTPException):
    return JSONResponse({"detail": e.detail}, e.status_code)


FRESH = {"Cache-Control": "no-cache"}      # ask each time if the file changed, or an old screen meets a new server


class FreshFiles(StaticFiles):
    def file_response(self, *a, **k):
        r = super().file_response(*a, **k)
        r.headers.update(FRESH)
        return r


async def home(_):
    return FileResponse(Path(__file__).parent / "static/index.html", headers=FRESH)


app = Starlette(routes=[
    Route("/", home),
    Route("/api/info", get(info)),
    Route("/api/patram", get(patram)),
    Route("/api/answer", get(answer)),
    Route("/api/mark", get(mark)),
    Route("/api/wanted", get(wanted)),
    Route("/api/orders", upload, methods=["POST"]),
    Route("/api/orders/{job_id}", get(reading)),
    Route("/page/{doc}/{page:int}.jpg", get(page_picture)),
    Mount("/", FreshFiles(directory=Path(__file__).parent / "static")),
], exception_handlers={HTTPException: say_problem})

if __name__ == "__main__":
    if sys.argv[1:] == ["first"]:
        sys.exit(save_first())
    import uvicorn
    shutil.rmtree(ROOT / "data/work/uploads", ignore_errors=True)     # a person's own papers do not outlive the app
    threading.Thread(target=draw_ahead, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8321, log_level="warning")
