"""How the way of asking for an answer was chosen, on the open questions only. The held back questions are not touched.

Rule, set before the run: take the way with the most right answers, counting plain search and the ledger together. Equal: the shorter input.

Round one, 24 December, seven pages in one question, right answers of 80 for plain search and the ledger together: a form with the
status first 27, a form with the words first 61 (27 from pictures), a plain question 70 (71 from pictures). Reading the replies showed
that "No, I don't know" was marked as an answer, that page labels were mixed up with printed page numbers, and that neighbouring
orders were mixed up. Round two fixed the first and tried one page at a time: from text 88, from pictures 92, against 86 and 86 for all
pages in one question. Its replies showed that one page cannot know whether it counted on the day asked about, so it said "I don't know".
Round three left the day to code: page 99, page with the exact words first 99 (its two line replies were first read wrongly, as 96), and a
second question to choose between the page answers did not help (99 and 93). Round four, below and the last, asks both in the present
tense and for the new amount only.

  python eval/try_answers.py          ask Patram (needs PATRAM_URL) and print; without it, print from the saved replies
"""
import sys

from run import TODAY, NotSaved, Run
from still_in_force.ledger import Ledger
from still_in_force.methods import ask
from still_in_force.scoring import mark
from still_in_force.search import PageSearch


def main():
    run = Run()
    run.unpack()
    pages, (orders, _), qs = run.pages(), run.orders(), run.questions(False)
    book, search = Ledger(orders), PageSearch(pages, run.title)
    print(f"{len(qs)} open questions, {sum(q['kind'] not in ('not_in_papers', 'chain_incomplete') for q in qs)} with an answer in the papers")
    for seen, picture in (("pictures", run.picture),):
        for form in ("page", "page words"):
            total = 0
            for method in ("plain", "ledger"):
                rows = [mark(q, r) for q, r in zip(qs, run.each(lambda q: ask(method, q, pages, search, book, run.model, TODAY, form, picture), qs))]
                can = [r for r in rows if r["answerable"]]
                total += sum(r["right"] for r in rows)
                print(f"{seen:8} {form:11} {method:6} right {sum(r['right'] for r in rows)} of {len(rows)}: with an answer {sum(r['right'] for r in can)} of {len(can)}, "
                      f"right page {sum(r['cited'] for r in can)}, old rule {sum(r['dead_rule'] for r in rows)}, wrongly refused {sum(r['wrongly_refused'] for r in can)}, "
                      f"rightly refused {sum(r['right'] for r in rows if not r['answerable'])} of {len(rows) - len(can)}", flush=True)
            print(f"{seen:8} {form:11} together {total}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except NotSaved as e:
        sys.exit(f"Not finished: {e}")
