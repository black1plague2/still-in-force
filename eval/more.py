"""Counts that the main report does not print. All from saved replies; no GPU, no PDFs.

1. The main measure on the held back questions: only those with an answer in the papers, question by question.
2. The three readers against each other, with the same plain search.
3. Whether the ledger agrees with the hand reading on what is in force today, on orders no held back question rests on.
4. Orders that replace "all earlier instructions" and name none: how many there are, and what a blind rule would do. This was counted
   after the held back run, on the same open orders as 3. No rule was changed for it.
5. Time and cost of reading.
Run: python eval/more.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
from run import TODAY, Run, psv
from still_in_force.ledger import BLANKET, Ledger
from still_in_force.methods import ask
from still_in_force.scoring import is_holdout, mark
from still_in_force.search import PageSearch

READ_MINUTES, READ_PAGES, USD_AN_HOUR = 14, 701, 3.19       # measured on 24 December 2026, one RTX PRO 6000 card


def pairs(a, b):
    return f"{sum(x and not y for x, y in zip(a, b))} to {sum(y and not x for x, y in zip(a, b))}"


def questions(run, book):
    pages = run.pages()
    ways = {"plain search": ("plain", pages, run.picture), "newest order first": ("newest", pages, run.picture), "ledger": ("ledger", pages, run.picture),
            "Windows reader": ("plain", run.windows_text(), None), "text inside the PDFs": ("plain", run.pdf_text(), None)}
    search = {n: PageSearch(p, run.title) for n, (_, p, _) in ways.items()}
    for held in (True, False):
        qs = run.questions(held)
        got = {n: [mark(q, r) for q, r in zip(qs, run.each(lambda q: ask(m, q, p, search[n], book, run.model, TODAY, picture=pic), qs))] for n, (m, p, pic) in ways.items()}
        right = {n: [x["right"] for x in g] for n, g in got.items()}
        can = [i for i, x in enumerate(got["ledger"]) if x["answerable"]]
        only = lambda n: [right[n][i] for i in can]
        print(f"\n{'held back' if held else 'open'}: {len(can)} of {len(qs)} questions have an answer in the papers")
        for n in ways:
            print(f"  {n:22} right on those {sum(only(n)):3}")
        for n in ("plain search", "newest order first"):
            print(f"  ledger alone right to {n} alone right, on those: {pairs(only('ledger'), only(n))}")
        for n in ("Windows reader", "text inside the PDFs"):
            print(f"  Patram's pages alone right to {n} alone right, same plain search, all {len(qs)}: {pairs(right['plain search'], right[n])}")


def ledgers(run, book):
    gold = Ledger(run.gold())
    held = {s.split(":")[0] for q in psv(ROOT / "eval/questions.psv") if is_holdout(q) for s in q["source"].split(",") if s}
    docs = [d for d in gold.orders if d not in held and d in book.orders]
    hand, read = ({d: b.standing(d, on=TODAY).in_force for d in docs} for b in (gold, book))
    print(f"\nin force today, ledger on Patram's links against the hand reading: {sum(hand[d] == read[d] for d in docs)} of {len(docs)} agree")
    print(f"  still trusted though ended: {sum(read[d] and not hand[d] for d in docs)}, ended though it stands: {sum(hand[d] and not read[d] for d in docs)}")
    sweeping = [k for k in book.links if k.state == BLANKET]
    print(f"\norders that say they replace all earlier ones and name none: {len({k.source for k in sweeping})} of {len(book.orders)}")
    swept = {d for k in sweeping for d in k.candidates if book.orders[k.source].dated > book.orders[d].dated and book.orders[k.source].in_effect_from <= TODAY}
    print(f"  a blind rule would end {len(swept & set(docs))} of the {len(docs)} orders above: {sum(not hand[d] for d in docs if d in swept)} that have ended, {sum(hand[d] for d in docs if d in swept)} that still stand")


def main():
    run = Run()
    run.unpack()
    run.model.url = ""
    book = Ledger(run.orders()[0])
    questions(run, book)
    ledgers(run, book)
    print(f"\nreading: {READ_PAGES} pages in {READ_MINUTES} minutes, so {1000 * READ_MINUTES / READ_PAGES:.0f} minutes and {1000 * READ_MINUTES / READ_PAGES / 60 * USD_AN_HOUR:.2f} USD for 1,000 pages")


if __name__ == "__main__":
    main()
