"""The ways of answering that we compare. Same search, same answer step; only the choice and labelling of pages differ."""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .ledger import AMEND, ENDS, EXTEND, LEANS, UNCHANGED, Ledger
from .prompts import answer_prompt, choose_prompt, page_prompt, without_day
from .records import read_answer
from .search import PageSearch

METHODS = ("plain", "newest", "long", "ledger")
FIRST, SHOWN, LONG_CHARS = 14, 7, 60_000
FORM, PICTURES = os.environ.get("ANSWER_FORM", "page"), 5      # how the answer is asked for; the choice is made in eval/try_answers.py


def day(q: dict, today: date) -> date:
    return date.fromisoformat(q["as_of"]) if q["as_of"] else today


def pick_pages(method: str, q: dict, search: PageSearch, book: Ledger, today: date, room: int = LONG_CHARS) -> list[tuple[str, int]]:
    on = day(q, today)
    dated = lambda key: book.orders[key[0]].dated if key[0] in book.orders else date.min
    if method == "ledger":
        found = search.top(q["question"], 3 * FIRST)       # ended orders are passed over, so it looks further to open as many pages
        picked: list[tuple[str, int]] = []
        for key in found:
            for doc in [key[0], *later_orders(book, key[0], on)]:
                page = key if doc == key[0] else next(iter(search.top(q["question"], 1, {doc})), None)
                if page and page not in picked and (doc not in book.orders or book.standing(doc, on=on).in_force):
                    picked.append(page)
            if len(picked) >= SHOWN:
                break
        return picked[:SHOWN]
    # The simple methods also skip orders that had not started on the day asked about, by the same start date the ledger uses.
    open_docs = {d for d, _ in search.tf if d not in book.orders or book.orders[d].in_effect_from <= on}
    if method == "long":
        out, size = [], 0
        for key in search.top(q["question"], 80, open_docs):
            size += search.letters[key]
            if size > room:
                break
            out.append(key)
        return out
    if method == "newest":
        return sorted(search.top(q["question"], FIRST, open_docs), key=dated, reverse=True)[:SHOWN]
    return search.top(q["question"], SHOWN, open_docs)


def later_orders(book: Ledger, doc: str, on: date) -> list[str]:
    """Orders that changed this one, and the ones that changed those, oldest first."""
    seen, queue = [], [doc]
    while queue:
        cur = queue.pop(0)
        for k in book.links:
            if k.target == cur and k.source not in seen and k.source != doc and k.effect.action != UNCHANGED \
                    and book.orders[k.source].in_effect_from <= on:
                seen.append(k.source)
                queue.append(k.source)
    return sorted(seen, key=lambda d: book.orders[d].dated)


def label(key: tuple[str, int], method: str, book: Ledger, on: date) -> str:
    doc, page = key
    order = book.orders.get(doc)
    head = f"[{doc}:{page}]"
    if not order:
        return head
    head += f" order {order.number} dated {order.dated}"
    if method != "ledger":
        return head
    s, notes = book.standing(doc, on=on), []
    doubt = [k for k in s.maybe_replaced_by if book.standing(k.source, on=on).in_force]
    notes.append("REPLACED" if not s.in_force else "MAY BE REPLACED" if any(k.target == doc for k in doubt) else "STANDS")
    if order.bundle_from and page >= order.bundle_from:
        notes.append("this page starts or follows another order copied into the same file, so its own date is not known")
    done = {"amend": "changed", "replace": "replaced", "withdraw": "withdrawn"}
    notes += [f"{'paragraph ' + k.effect.para if k.effect.para else 'part'} {'' if k.counts else 'may be '}{done[k.effect.action]} by {k.source}"
              for k in s.see_also if k.effect.action in ENDS | {AMEND}]
    notes += [f"may already have been replaced by order {k.effect.number} dated {k.effect.dated}, WHICH IS NOT IN THESE PAPERS"
              for k in s.perhaps_replaced_by_missing]
    notes += [f"may be replaced by {k.source}" for k in doubt]
    # What it replaced is dead either way. What it only changes or explains matters, and the reader must know it is missing.
    notes += [f"{k.effect.action}s order {k.effect.number} dated {k.effect.dated}, WHICH IS NOT IN THESE PAPERS"
              for k in book.missing() if k.source == doc and k.effect.action in LEANS | {EXTEND}]
    return head + " | " + "; ".join(notes)


def ask_pages(method: str, q: dict, pages: dict, search: PageSearch, book: Ledger, model, today: date, form: str, picture=None) -> dict:
    """Ask about one page at a time. Every method sees the same page answers; what differs is which pages it opens and which answer it takes."""
    on, base = day(q, today), "plain" if method == "public" else method
    keys = pick_pages(base, q, search, book, today)

    def one(key):
        prompt = page_prompt(without_day(q["question"], q["as_of"]), search.title.get(key[0], ""), None if picture else pages[key], "words" in form)
        return read_answer(model.ask(prompt, image=(lambda: [picture(*key)]) if picture else None, max_tokens=200, label=f"page {q['id']} {key[0]}:{key[1]}"), "words" in form)
    with ThreadPoolExecutor(SHOWN) as pool:
        said = [(k, a) for k, a in zip(keys, pool.map(one, keys)) if a["status"] == "answered"]
    seen = {"pages": [f"{d}:{p}" for d, p in keys]}
    if not said:
        return dict(status="not_in_papers", answer="", source="", missing_date="") | seen
    # The ledger may know of an order in between that nobody gave us. An answer from an unbroken chain goes first.
    gap = lambda doc: book.standing(doc, on=on).perhaps_replaced_by_missing if base == "ledger" and doc in book.orders else []
    said.sort(key=lambda x: bool(gap(x[0][0])))
    best = 0
    if "choose" in form and len(said) > 1:
        about = lambda k: label(k, base, book, on).split(" ", 1)[-1]        # without the page label; the letter stands for it
        lines = "\n".join(f"{chr(65 + n)}. {about(k)}: {a['answer']}" for n, (k, a) in enumerate(said))
        reply = model.ask(choose_prompt(base, q["question"], on.isoformat(), lines), max_tokens=8, label=f"choose {method} {q['id']}")
        if m := re.search(r"\b([A-Z])\b", reply):
            best = ord(m[1]) - 65 if ord(m[1]) - 65 < len(said) else 0
    (doc, page), answer = said[best]
    found = dict(status="answered", answer=answer["answer"], source=f"{doc}:{page}", missing_date="") | seen
    if gone := gap(doc):        # the answer on this page may be out of date, and code says so
        return found | dict(status="chain_incomplete", answer="", missing_date=max(k.effect.dated for k in gone).isoformat())
    return found


def ask(method: str, q: dict, pages: dict, search: PageSearch, book: Ledger, model, today: date, form: str = FORM, picture=None) -> dict:
    """picture(doc, page) gives page pictures: then Patram answers from up to five of them instead of from its own text."""
    if form.startswith("page") and method != "long":       # "long" is the way that puts everything in one question
        return ask_pages(method, q, pages, search, book, model, today, form, picture)
    form = "plain" if form.startswith("page") else form
    if method == "long":        # as many pages as fit, as words; pictures would stop at five
        picture = None
    on, reply = day(q, today), ""
    base = "plain" if method == "public" else method
    for room in ((LONG_CHARS, LONG_CHARS // 2, LONG_CHARS // 4) if method == "long" else (LONG_CHARS,)):
        keys = pick_pages(base, q, search, book, today, room)
        if picture:
            keys = keys[:PICTURES]
            text = "The pages, in order:\n" + "\n".join(f"{n}. {label(k, base, book, on)}" for n, k in enumerate(keys, 1))
        else:
            text = "\n\n".join(label(k, base, book, on) + "\n" + pages[k] for k in keys) or "[no pages found]"
        reply = model.ask(answer_prompt(method, q["question"], on.isoformat(), text, form), image=(lambda: [picture(*k) for k in keys]) if picture else None, max_tokens=250, label=f"{method} {q['id']}")
        if reply:       # an empty reply means the prompt was too long for the model, so fewer pages are tried
            break
    return read_answer(reply) | {"pages": [f"{d}:{p}" for d, p in keys]}
