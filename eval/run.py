"""Run the evaluation and print every table.

  python eval/run.py report             print results from saved Patram replies, no GPU needed
  python eval/run.py read               Patram transcribes every page (needs PATRAM_URL)
  python eval/run.py links              Patram reads which older orders each order changes, twice
  python eval/run.py answer [--holdout] answer the questions with every method
  python eval/run.py removal            take one order away at a time and see if its absence is noticed
  python eval/run.py ocr                read every page with the reader built into Windows, for comparison (Windows only, no GPU)

The holdout is off until --holdout is given, so it can be run once at the end.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
from still_in_force import prompts
from still_in_force.ledger import ALL, Ledger, Order, cited_number, norm_number, para_key
from still_in_force.methods import METHODS, ask
from still_in_force.model import NotSaved, Patram, short
from still_in_force.records import check_words, effects_from, gold_orders, merge_reads, possible, psv, read_date, read_json, titles, topics
from still_in_force.scoring import difference, interval, is_holdout, mark, wilson
from still_in_force.search import PageSearch

TODAY = date(2026, 12, 23)
NEW_ORDER = re.compile(r"office\s+memorandum|\border\b\s*$", re.I | re.M)
CITES = re.compile(r"supers|modif|amend|clarif|corrig|may be read|withdraw|continuation|substitut|even n|appendix|done away", re.I)


ONE_AT_A_TIME = threading.Lock()   # the PDF library is not safe to use from two threads


@lru_cache(64)      # one page is asked about up to four times, and drawing it is slower than sending it
def draw(pdf: str, page: int, dpi: int) -> bytes:
    import fitz
    with ONE_AT_A_TIME, fitz.open(pdf) as f:
        return f[page - 1].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY).tobytes("png")


def unwrap(text):
    """Patram puts a whole page between ```markdown and ```. The saved reply keeps them; nobody else needs them."""
    text = re.sub(r"\A\s*```\w*[ \t]*\n", "", text)
    return re.sub(r"\n?```\s*\Z", "", text)


class Run:
    def __init__(self, root=ROOT, model=None, files=None, workers=None, pdfs=None, topic=None):
        self.root, self.workers = Path(root), workers or int(os.environ.get("WORKERS", 4))
        self.model = model or Patram(self.root / "runs/patram_replies.jsonl")
        self.pdfs = Path(pdfs or ROOT / "data/pdfs")
        self.topic = topic or topics(ROOT / "data/orders_files.csv")
        self.files = files or sorted(self.topic)
        self.title = {d: t for d, t in titles(ROOT / "data/orders_files.csv").items() if d in self.topic} if topic is None else {}

    def picture(self, doc, page, dpi=150):
        return draw(str(self.pdfs / f"{doc}.pdf"), page, dpi)

    def page_list(self):
        saved = self.pdfs.parent / "page_counts.json"
        if not saved.exists():
            import fitz
            saved.write_text(json.dumps({d: len(fitz.open(self.pdfs / f"{d}.pdf")) for d in sorted(self.topic)}), encoding="utf8")
        counts = json.loads(saved.read_text(encoding="utf8"))
        return [(d, p) for d in self.files for p in range(1, counts[d] + 1)]

    def each(self, work, items):
        """A few requests at a time; the server batches them."""
        with ThreadPoolExecutor(self.workers) as pool:
            return list(pool.map(work, items))

    # Replies are keyed by page picture and prompt. The index lets a report run without the PDFs.
    def look(self, name, doc, page, prompt, max_tokens):
        path = self.root / f"runs/{name}-{short(prompt)}/{doc}_{page}.txt"
        if path.exists():
            return path.read_text(encoding="utf8")
        reply = self.model.ask(prompt, self.picture(doc, page), max_tokens, f"{name} {doc}:{page}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(reply, encoding="utf8")
        return reply

    def unpack(self):
        """Saved replies about pages, put back as one file each. The report then needs neither the PDFs nor a GPU."""
        for line in self.model.saved.read_text(encoding="utf8").splitlines() if self.model.saved.exists() else []:
            r = json.loads(line)
            name, _, where = r["label"].partition(" ")
            if "asked" in r and re.fullmatch(r"\w+:\d+", where):
                path = self.root / f"runs/{name}-{r['asked']}/{where.replace(':', '_')}.txt"
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(r["reply"], encoding="utf8")

    def pages(self):
        keys = self.page_list()
        return dict(zip(keys, self.each(lambda k: unwrap(self.look("text", *k, prompts.READ_PAGE, 3000)), keys)))

    def pdf_text(self):
        """The other way of reading: the words a normal PDF reader finds. Pictures of pages give nothing."""
        saved = self.root / "runs/pdf_text.json"
        if saved.exists():
            text = json.loads(saved.read_text(encoding="utf8"))
        else:
            import fitz
            text = {}
            for d in self.files:
                with ONE_AT_A_TIME, fitz.open(self.pdfs / f"{d}.pdf") as pdf:
                    text |= {f"{d}:{i}": p.get_text() for i, p in enumerate(pdf, 1)}
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps(text, ensure_ascii=False), encoding="utf8")
        return {(k.split(":")[0], int(k.split(":")[1])): t for k, t in text.items()}

    def windows_text(self, make=False):
        """A second reader that can read scans: the one built into Windows. Saved once, then printed from anywhere."""
        saved = self.root / "runs/windows_ocr.json"
        text = json.loads(saved.read_text(encoding="utf8")) if saved.exists() else {}
        todo = [k for k in self.page_list() if f"{k[0]}:{k[1]}" not in text] if make else []
        for i in range(0, len(todo), 40):       # a few pages on disk at a time
            with tempfile.TemporaryDirectory() as tmp:
                for d, p in todo[i:i + 40]:
                    (Path(tmp) / f"{d}-{p}.png").write_bytes(self.picture(d, p))
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "eval/windows_ocr.ps1"), tmp], check=True)
                text |= {f.stem.replace("-", ":"): f.read_text(encoding="utf-8-sig") for f in Path(tmp).glob("*.txt")}
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps(text, ensure_ascii=False), encoding="utf8")
            print(f"{len(text)} pages", flush=True)
        return {(k.split(":")[0], int(k.split(":")[1])): t for k, t in text.items() if k.split(":")[0] in set(self.files)}

    def orders(self):
        pages = self.pages()

        def one(doc):
            head = read_json(self.look("header", doc, 1, prompts.HEADER, 300)) or {}
            dated = read_date(head.get("date"))
            effects = []
            for d, p in [k for k in pages if k[0] == doc]:
                if p == 1 or CITES.search(pages[d, p]):
                    a, b = (check_words(effects_from(self.look(n, d, p, pr, 900), p), pages[d, p])
                            for n, pr in (("changes_a", prompts.CHANGES_A), ("changes_a", prompts.CHANGES_B)))
                    effects += merge_reads(a, b)
            if dated is None:
                return doc, None
            # A later page headed like an order is another order in the same file, and page 1 does not date it.
            effects = possible(effects, dated)
            others = [p for d, p in pages if d == doc and p > 1 and NEW_ORDER.search(pages[d, p][:900]) and re.search(r"\bno\s*\.", pages[d, p][:900], re.I)]
            effects = [e for e in effects if not others or e.page < min(others)]       # what a copied order says is not said by this one
            return doc, Order(doc, str(head.get("number") or ""), dated, effects, read_date(head.get("effective_from")), self.topic[doc],
                              str(head.get("subject") or ""), min(others, default=0))
        found = self.each(one, self.files)
        return [o for _, o in found if o], [d for d, o in found if not o]

    def questions(self, holdout):
        return [q for q in psv(ROOT / "eval/questions.psv") if is_holdout(q) == holdout]

    def answers(self, holdout=False):
        pages, (orders, _) = self.pages(), self.orders()
        book, search, out = Ledger(orders), PageSearch(pages, self.title), {}
        qs, bare = self.questions(holdout), self.pdf_text()
        # Same questions, same search, same answer step. "pdf text" is the plain method without Patram's reading.
        others = [("pdf text", bare)] + ([("windows", w)] if (w := self.windows_text()) else [])
        for name, m, text, find in [*((n, "plain", t, PageSearch(t, self.title)) for n, t in others), *((m, m, pages, search) for m in METHODS)]:
            see = self.picture if text is pages else None       # Patram reads the page itself; the other readers only have their words
            out[name] = [mark(q, r) for q, r in zip(qs, self.each(lambda q: ask(m, q, text, find, book, self.model, TODAY, picture=see), qs))]
        return out

    def removals(self):
        """Take away the order that ruled on a day, and ask about that day. The right reply is that an order is missing, with its date."""
        out = {m: [] for m in METHODS}
        questions = {q["id"]: q for q in self.questions(False)}
        for case in psv(ROOT / "eval/removals.psv"):
            qid, doc, on = case["question"], case["remove"], case["as_of"]
            if doc not in self.files:
                continue
            left = Run(self.root, self.model, [d for d in self.files if d != doc], self.workers, self.pdfs, self.topic)
            pages, (orders, _) = left.pages(), left.orders()
            book, search = Ledger(orders), PageSearch(pages, self.title)
            gone = next(o.dated for o in self.gold() if o.id == doc).isoformat()
            for m in METHODS:
                r = ask(m, questions[qid] | {"as_of": on, "id": f"{qid} without {doc}"}, pages, search, book, self.model, TODAY, picture=left.picture)
                found = read_date(r.get("missing_date"))
                out[m].append(dict(chain=questions[qid]["chain"], noticed=r.get("status") == "chain_incomplete",
                                   named=r.get("status") == "chain_incomplete" and found is not None and found.isoformat() == gone,
                                   wrong_answer=r.get("status") == "answered"))
        return out

    def gold(self):
        return gold_orders(ROOT / "eval/gold_orders.psv", self.topic, titles(ROOT / "data/orders_files.csv"))

    def link_score(self):
        """Exact on action, number, date and paragraph, against the orders read by hand."""
        read = {o.id: o for o in self.orders()[0]}
        # "Even number" and the same number written out are one order, so both are compared as the number they stand for.
        cited = lambda o, e: (e.number if e.number == ALL else norm_number(cited_number(o, e)), e.dated)
        key = lambda o, e: (e.action, *cited(o, e), para_key(e.para))
        gold, kinds = [o for o in self.gold() if o.id in self.files], {}
        n = found = full = said = right = sure = sure_right = 0
        for g in gold:
            got = read[g.id].effects if g.id in read else []
            want, want_cited, have = {key(g, e) for e in g.effects}, {cited(g, e) for e in g.effects}, {key(g, e) for e in got}
            for k in want:
                row = kinds.setdefault(k[0], [0, 0])
                row[0] += k in have; row[1] += 1
            n += len(want)
            full += len(want & have)
            found += sum(cited(g, e) in {cited(g, x) for x in got} for e in g.effects)
            said += len(got); right += sum(cited(g, e) in want_cited for e in got)
            sure += sum(e.agreed for e in got); sure_right += sum(e.agreed and cited(g, e) in want_cited for e in got)
        dates = sum(g.id in read and read[g.id].dated == g.dated for g in gold)
        return dict(orders=len(gold), printed_date_right=dates, links=n, cited_order_right=found, all_fields_right=full,
                    links_said=said, said_right=right, both_reads_agree=sure, agree_right=sure_right,
                    reads_differ=said - sure, differ_right=right - sure_right, by_kind={k: f"{a} of {b}" for k, (a, b) in sorted(kinds.items())})


def table(marks, counts=False):
    """Shares with intervals that resample whole subjects. The held out set has only 5 subjects, so it gets plain counts."""
    kinds = sorted({r["kind"] for r in marks[METHODS[0]]})
    lines = [f"{'method':8} {'right':>24} {'right with the page':>24} {'used a dead rule':>24} {'refused wrongly':>24} {'old and new both':>17}"]
    def cell(rows, f):
        if counts:
            k = sum(r[f] for r in rows)
            return "{}/{} ({:.0%} to {:.0%})".format(k, len(rows), *wilson(k, len(rows)))
        return "{:.1%} ({:.0%} to {:.0%})".format(*interval(rows, f))
    for m, rows in marks.items():
        can = [r for r in rows if r["answerable"]]      # only these can be refused wrongly
        lines.append(f"{m:8} {cell(rows, 'right'):>24} {cell(rows, 'cited'):>24} {cell(rows, 'dead_rule'):>24} {cell(can, 'wrongly_refused'):>24} {sum(r['hedged'] for r in rows):>17}")
    lines.append("\nthe ledger against each other way, on the same questions")
    for m in [m for m in marks if m != "ledger"]:
        d = difference(marks["ledger"], marks[m])
        lines.append(f"{m:8} only the ledger right {d['won']:>3}   only the other right {d['lost']:>3}   gap {d['gap']:+.1%}" + ("" if counts else f" ({d['low']:+.0%} to {d['high']:+.0%})"))
    lines.append("\nright answers by kind of question")
    lines.append(f"{'method':8} " + " ".join(f"{k:>17}" for k in kinds))
    for m, rows in marks.items():
        part = [[r["right"] for r in rows if r["kind"] == k] for k in kinds]
        lines.append(f"{m:8} " + " ".join(f"{sum(p):>12}/{len(p):<4}" for p in part))
    dated = {m: [r["right"] for r in rows if r["dated"]] for m, rows in marks.items()}
    lines.append("\nright answers when the question names a day: " + ", ".join(f"{m} {sum(p)}/{len(p)}" for m, p in dated.items()))
    return "\n".join(lines)


def removal_table(out):
    lines = [f"{'method':8} {'noticed':>10} {'named the order':>17} {'answered anyway':>17}"]
    for m, rows in out.items():
        lines.append(f"{m:8} " + " ".join(f"{sum(r[f] for r in rows):>{w}}/{len(rows)}" for f, w in (("noticed", 7), ("named", 14), ("wrong_answer", 14))))
    return "\n".join(lines)


def public_part():
    import public
    if not (public.DATA / "chosen.json").exists():
        raise NotSaved("the public questions are not here")
    run, questions = public.saved_run()
    run.model.url = ""
    return public.report(run, questions)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("step", nargs="?", default="report", choices=["report", "read", "links", "answer", "removal", "ocr"])
    a.add_argument("--holdout", action="store_true")
    a.add_argument("--only", help="comma separated order ids, for a short trial")
    args = a.parse_args()
    run = Run(files=args.only.split(",") if args.only else None)
    run.unpack()
    if args.step == "report":
        run.model.url = ""      # a report only prints what is saved; it can never run the holdout by accident
    started = time.time()
    try:
        if args.step == "ocr":
            print(len(run.windows_text(make=True)), "pages read by Windows")
            return
        if args.step == "read":
            pages = run.pages()
            print(f"{len(pages)} pages read, {sum(not t.strip() for t in pages.values())} empty, {time.time() - started:.0f} seconds, {run.workers} at a time")
            return
        if args.step in ("links", "report"):
            print("link reading:", json.dumps(run.link_score(), indent=1))
            undated = run.orders()[1]
            print(f"orders whose date could not be read: {len(undated)} {undated}")
            pages, cut = run.pages(), [c for c in run.model.cut if c.startswith("text ")]
            print(f"pages with [unreadable] words: {sum('[unreadable]' in t for t in pages.values())} of {len(pages)}, cut off at the length limit: {len(cut)}, empty: {sum(not t.strip() for t in pages.values())}")
        if args.step in ("answer", "report"):
            for hold in ([True] if args.holdout else [False]):
                print(f"\n{'holdout' if hold else 'open'} questions")
                print(table(run.answers(hold), counts=hold))
        if args.step == "removal":
            print(removal_table(run.removals()))
        if args.step == "report":
            for name, part in (("one order taken away", lambda: removal_table(run.removals())),
                               ("holdout questions", lambda: table(run.answers(True), counts=True)), ("public questions, ViDoSeek", public_part)):
                try:
                    print(f"\n{name}\n{part()}")
                except NotSaved:
                    print("not run yet")
    except NotSaved as e:
        sys.exit(f"Not finished: {e}")


if __name__ == "__main__":
    main()
