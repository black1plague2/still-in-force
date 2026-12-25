"""What can be measured with no model at all.

1. How many answers sit on a page that a normal PDF text reader can see.
2. Which pages each method would hand to the model, using order links read by hand (the best the ledger could do).
   The same on the open questions with the pages as the reader built into Windows sees them, scans included.
3. Whether the ledger notices when an order is taken out of the middle of a chain, and how often it raises a false doubt.
Run: python eval/evidence.py
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
from still_in_force.ledger import Ledger
from still_in_force.methods import METHODS, day, pick_pages
from still_in_force.records import gold_orders, psv, titles, topics
from still_in_force.ledger import REPLACE
from still_in_force.scoring import is_holdout, matches, plain
from still_in_force.search import PageSearch

TODAY = date(2026, 12, 23)


def taken_away(orders):
    """Every order that replaced one we hold and was itself cited later: remove it, and see if the older one still looks fine."""
    book, out = Ledger(orders), []
    for x in orders:
        older = [k.target for k in book.links if k.source == x.id and k.counts and k.effect.action == REPLACE and not k.effect.para]
        if older and any(k.target == x.id and k.counts for k in book.links):
            s = Ledger([o for o in orders if o.id != x.id]).standing(older[0], on=x.in_effect_from)
            out.append((x.id, any(k.effect.dated == x.dated for k in s.perhaps_replaced_by_missing)))
    return out


def false_doubts(orders, questions):
    """Answerable questions whose own order would carry a warning it does not deserve."""
    book, n = Ledger(orders), 0
    for q in questions:
        docs = [s.split(":")[0] for s in q["source"].split(",") if s.split(":")[0] in book.orders]
        n += bool(docs) and all((s := book.standing(d, on=day(q, TODAY))).perhaps_replaced_by_missing or not s.in_force for d in docs)
    return n


def main():
    qs = [q for q in psv(ROOT / "eval/questions.psv") if q["source"]]
    raw = json.loads((ROOT / "runs/pdf_text.json").read_text(encoding="utf8"))
    text = {(k.split(":")[0], int(k.split(":")[1])): t for k, t in raw.items()}
    split = lambda q: [(s.split(":")[0], int(s.split(":")[1])) for s in q["source"].split(",")]
    seen = [any(len(text.get(k, "").strip()) > 200 for k in split(q)) for q in qs]
    print(f"answers on a page with PDF text: {sum(seen)} of {len(qs)}")
    files = ROOT / "data/orders_files.csv"
    orders = gold_orders(ROOT / "eval/gold_orders.psv", topics(files), titles(files))
    book = Ledger(orders)
    readable = [q for q, s in zip(qs, seen) if s]
    print(f"\namong those {len(readable)}, with PDF text and hand read links:")
    shown_pages(readable, PageSearch(text), book, split)
    saved = ROOT / "runs/windows_ocr.json"
    if saved.exists():
        win = {(k.split(":")[0], int(k.split(":")[1])): t for k, t in json.loads(saved.read_text(encoding="utf8")).items()}
        opened = [q for q in qs if not is_holdout(q)]
        value = [q for q in opened if any(c.isdigit() for c in q["must"]) and "^" not in q["must"]]
        reads = lambda pages: sum(any(matches(plain(pages.get(k, "")), q["must"]) for k in split(q)) for q in value)
        print(f"\nopen questions whose answer is a number: the number is legible on the right page in PDF text {reads(text)}, Windows {reads(win)}, of {len(value)}")
        print(f"\nall {len(opened)} open answerable questions, with Windows text and hand read links:")
        shown_pages(opened, PageSearch(win), book, split)
    gone = taken_away(orders)
    print(f"\none order taken out of a chain, hand read links: noticed and named {sum(ok for _, ok in gone)} of {len(gone)}; not noticed: {', '.join(d for d, ok in gone if not ok)}")
    print(f"questions whose own order carries a false doubt: {false_doubts(orders, qs)} of {len(qs)}")


def shown_pages(readable, search, book, split):
    for m in METHODS:
        right = dead = shown = 0
        for q in readable:
            keys = pick_pages(m, q, search, book, TODAY)
            right += any(k in keys for k in split(q))
            on = day(q, TODAY)
            bad = [k for k in keys if k[0] in book.orders and not book.standing(k[0], on=on).in_force]
            dead += bool(bad); shown += len(keys)
        print(f"  {m:7} right page shown {right:3}/{len(readable)}   a replaced order also shown {dead:3}/{len(readable)}   pages each {shown/len(readable):.1f}")


if __name__ == "__main__":
    main()
