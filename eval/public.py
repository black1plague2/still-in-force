"""The public benchmark part: ViDoSeek (Apache 2.0), questions over slide decks and reports.

It checks plain question answering with page citations. It has no replaced rules, so it says nothing about the ledger.

  python eval/public.py prepare FOLDER   pick 150 questions from vidoseek.json, 30 more for the trial, and take only their PDFs from the zip
  python eval/public.py ocr              the reader built into Windows reads those pages, for comparison
  python eval/public.py read             Patram reads them too (needs PATRAM_URL)
  python eval/public.py trial            three ways of asking, on the 30 trial questions, which come from other documents
  python eval/public.py report           answer and mark, from saved replies when they are there

Our page question was written for government orders and these are slides, so the way of asking is chosen by the trial and never by the
150 questions. The rule, set before the trial ran: the way with the most right answers over all three readers together; if equal, the
one listed first in WAYS. Patram answers from page pictures, as on the orders. The other two readers give words, and Patram answers from those.

Marking uses fixed rules only. The authors of ViDoSeek mark with a language model, so our numbers are not comparable to theirs.
"""
import json
import random
import re
import sys
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
from run import TODAY, Run
from still_in_force.ledger import Ledger
from still_in_force.methods import ask, pick_pages
from still_in_force.model import NotSaved, Patram
from still_in_force.records import read_answer
from still_in_force.scoring import interval, plain
from still_in_force.search import PageSearch

DATA, COUNT, SEED, TRIAL = ROOT / "data/public", 150, 23, 30
WAYS = ("page", "short", "all")     # as on the orders; one page at a time in neutral words; up to five pages in one question
SHORT = """Question: {question}
Answer from this page only, in a few words. If nothing on this page answers the question, say only: I don't know."""


def choose(examples: list[dict], count=COUNT, seed=SEED) -> tuple[dict[str, str], list[dict]]:
    """Whole documents in random order until there are enough questions, so few pages need reading."""
    by_file: dict[str, list[dict]] = {}
    for e in examples:
        by_file.setdefault(e["meta_info"]["file_name"], []).append(e)
    files, names, out = sorted(by_file), {}, []
    random.Random(seed).shuffle(files)
    for f in files:
        if len(out) >= count:
            break
        names[f"pub_{len(names) + 1:03d}"] = f
        doc = f"pub_{len(names):03d}"
        for e in sorted(by_file[f], key=lambda e: e["uid"]):
            out.append(dict(id=e["uid"], chain=doc, kind=e["meta_info"]["query_type"], as_of="", question=e["query"],
                            answer=str(e["reference_answer"]), pages=[f"{doc}:{p}" for p in e["meta_info"]["reference_page"]]))
    return names, out[:count]


def overlap(said: str, true: str) -> float:
    """Shared words, from 0 to 1 (token F1)."""
    a, b = (Counter(re.findall(r"[a-z0-9.%]+", plain(s))) for s in (said, true))
    same = sum((a & b).values())
    return 2 * same / (sum(a.values()) + sum(b.values())) if same else 0.0


def mark(q: dict, reply: dict) -> dict:
    said = str(reply.get("answer") or "") if reply.get("status") == "answered" else ""
    # A page counts when any page the authors name was shown, or cited.
    words = lambda s: Counter(re.findall(r"[a-z0-9.%]+", plain(s)))
    want, got = words(q["answer"]), words(said)
    held = sum((want & got).values()) / max(1, sum(want.values()))       # how much of the true answer was said
    # Short answers and full sentences both count: most of the true words are there, or the answer is a clean piece of the true one.
    piece = bool(said) and plain(said).strip(". ") in plain(q["answer"]) and any(w.isdigit() or len(w) > 3 for w in got)
    return dict(chain=q["chain"], found=bool(set(q["pages"]) & set(reply["pages"])), cited=str(reply.get("source", "")).strip("[] ") in q["pages"],
                right=held >= 0.8 or piece, words=overlap(said, q["answer"]), refused=not said)


def split(examples: list[dict]) -> dict:
    """The 150 questions, and 30 for the trial from the documents that come next. No document is in both."""
    names, questions = choose(examples)
    every, rest = choose(examples, len(examples))
    trial = [q for q in rest if q["chain"] not in names][:TRIAL]
    return dict(names=names, questions=questions, trial_names={d: every[d] for d in sorted({q["chain"] for q in trial})}, trial=trial)


def prepare(folder: Path):
    chosen = split(json.loads((folder / "vidoseek.json").read_text(encoding="utf8"))["examples"])
    (DATA / "pdfs").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "vidoseek_pdf_document.zip") as z:
        inside = {PurePosixPath(n).name: n for n in z.namelist() if n.lower().endswith(".pdf") and "__MACOSX" not in n}
        for doc, f in (chosen["names"] | chosen["trial_names"]).items():
            (DATA / "pdfs" / f"{doc}.pdf").write_bytes(z.read(inside[f]))
    (DATA / "chosen.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1), encoding="utf8")
    print(len(chosen["names"]), "files,", len(chosen["questions"]), "questions;", len(chosen["trial_names"]), "files,", len(chosen["trial"]), "questions for the trial")


def answer(q: dict, pages: dict, search: PageSearch, model, way: str, picture=None) -> dict:
    if way != "short":
        return ask("public", q, pages, search, Ledger([]), model, TODAY, "status" if way == "all" else "page", picture)
    keys = pick_pages("plain", q, search, Ledger([]), TODAY)

    def one(key):
        prompt = ("" if picture else pages[key] + "\n\n") + SHORT.format(question=q["question"])
        return read_answer(model.ask(prompt, image=(lambda: [picture(*key)]) if picture else None, max_tokens=200, label=f"short {q['id']} {key[0]}:{key[1]}"))
    with ThreadPoolExecutor(7) as pool:
        said = [(k, a["answer"]) for k, a in zip(keys, pool.map(one, keys)) if a["status"] == "answered"]
    seen = {"pages": [f"{d}:{p}" for d, p in keys]}
    return dict(status="answered", answer=said[0][1], source=f"{said[0][0][0]}:{said[0][0][1]}") | seen if said else dict(status="not_in_papers", answer="", source="") | seen


def readers(run: Run) -> list[tuple]:
    return [("pdf text", run.pdf_text(), None), *((("windows", w, None),) if (w := run.windows_text()) else ()), ("patram", run.pages(), run.picture)]


def rows(run: Run, questions: list[dict], way: str) -> dict[str, list[dict]]:
    out = {}
    for name, pages, picture in readers(run):
        search = PageSearch(pages := {k: t for k, t in pages.items() if k[0] in set(run.files)})
        out[name] = [mark(q, r) for q, r in zip(questions, run.each(lambda q: answer(q, pages, search, run.model, way, picture), questions))]
    return out


def trial(run: Run, questions: list[dict]) -> str:
    right = {w: {n: sum(m["right"] for m in r) for n, r in rows(run, questions, w).items()} for w in WAYS}
    best = max(WAYS, key=lambda w: sum(right[w].values()))      # the first of equals
    (DATA / "way.json").write_text(json.dumps(dict(way=best, right=right, of=len(questions))), encoding="utf8")
    return "\n".join(f"{w:6} right of {len(questions)}: {r}, together {sum(r.values())}" for w, r in right.items()) + f"\nchosen: {best}"


def report(run: Run, questions: list[dict]) -> str:
    if not (DATA / "way.json").exists():
        raise NotSaved("the trial that picks the way of asking has not run")
    way = json.loads((DATA / "way.json").read_text(encoding="utf8"))["way"]
    lines, got = [f"{'reading':10} {'right page shown':>22} {'right page cited':>22} {'answer right':>22} {'no answer':>20}"], rows(run, questions, way)
    for name, marks in got.items():
        lines.append(f"{name:10} " + " ".join("{:>9.1%} ({:.0%} to {:.0%})".format(*interval(marks, f)) for f in ("found", "cited", "right", "refused")))
    for name in [n for n in got if n != "patram"]:
        pairs = [(a["right"], b["right"]) for a, b in zip(got["patram"], got[name])]
        lines.append(f"{name:10} only Patram's reading right {pairs.count((True, False)):3}   only this one right {pairs.count((False, True)):3}")
    return "\n".join(lines) + f"\nway of asking: {way}, {len(questions)} questions, {len({q['chain'] for q in questions})} documents"


def saved_run(part="questions") -> tuple[Run, list[dict]]:
    """Patram's replies sit straight in runs/, the only folder that both the cloud job and git keep."""
    chosen = json.loads((DATA / "chosen.json").read_text(encoding="utf8"))
    names = chosen["names"] | chosen["trial_names"]
    files = names if part == "everything" else chosen["names"] if part == "questions" else chosen["trial_names"]
    run = Run(DATA, Patram(ROOT / "runs/public_replies.jsonl"), sorted(files), pdfs=DATA / "pdfs", topic=names)
    run.unpack()
    return run, chosen["trial" if part == "trial" else "questions"]


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else "report"
    if step == "prepare":
        return prepare(Path(sys.argv[2]))
    if not (DATA / "chosen.json").exists():
        sys.exit("The public benchmark is not here yet. See python eval/public.py prepare")
    run, questions = saved_run("trial" if step == "trial" else "everything" if step in ("read", "ocr") else "questions")
    try:
        if step == "trial":
            return print(trial(run, questions))
        if step == "ocr":
            return print(len(run.windows_text(make=True)), "pages read by Windows")
        print(len(run.pages()), "pages read") if step == "read" else print(report(run, questions))
    except NotSaved as e:
        sys.exit(f"Not finished: {e}")


if __name__ == "__main__":
    main()
