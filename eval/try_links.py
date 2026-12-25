"""How the wording of the link question was chosen: each wording is tried on the same pages and compared with the orders read by hand.

Only orders that no held back question rests on are used, so the held back questions stay untouched.
  python eval/try_links.py          ask Patram (needs PATRAM_URL) and print; without it, print from the saved replies
"""
import sys

from run import CITES, ROOT, NotSaved, Run  # noqa: F401
from still_in_force import prompts
from still_in_force.ledger import ALL, cited_number, norm_number, para_key
from still_in_force.records import effects_from, merge_reads, possible, psv
from still_in_force.scoring import is_holdout


def from_text(prompt: str, text: str) -> str:
    """The same question, asked about the words Patram already read instead of the picture."""
    return "A page of a government order:\n\n" + text + "\n\n" + prompt.replace("Go through this page", "Go through the page above")


def main():
    run = Run()
    run.unpack()
    pages = run.pages()
    held = {s.split(":")[0] for q in psv(ROOT / "eval/questions.psv") if is_holdout(q) for s in q["source"].split(",") if s}
    gold = [g for g in run.gold() if g.id not in held]
    todo = [(g, p) for g in gold for d, p in pages if d == g.id and (p == 1 or CITES.search(pages[d, p]))]
    print(f"{len(gold)} orders, {len(todo)} pages")

    def ask(way, name, prompt):
        def one(item):
            g, p = item
            if way == "picture":
                return effects_from(run.look(name, g.id, p, prompt, 1500), p)
            text = from_text(prompt, pages[g.id, p])
            return effects_from(run.model.ask(text, None, 1500, f"{name}_text {g.id}:{p}"), p)
        return run.each(one, todo)

    reads = {(way, name): ask(way, name, prompt) for way in ("picture", "text")
             for name, prompt in (("changes_a", prompts.CHANGES_A), ("changes_b", prompts.CHANGES_B))}
    pa, pb, ta, tb = (reads[w, n] for w in ("picture", "text") for n in ("changes_a", "changes_b"))
    for label, a, b in (("picture, both wordings", pa, pb), ("text, both wordings", ta, tb), ("picture and text, first wording", pa, ta), ("picture and text, second wording", pb, tb),
                        ("first on the picture, second on the text", pa, tb), ("second on the picture, first on the text", pb, ta)):
        got = {g.id: [] for g in gold}
        for (g, p), x, y in zip(todo, a, b):
            got[g.id] += possible(merge_reads(x, y), g.dated)
        order = lambda g, e: (e.number if e.number == ALL else norm_number(cited_number(g, e)), e.dated)
        whole = lambda g, e: (e.action, *order(g, e), para_key(e.para))
        ends = lambda g, e: (e.action in ("replace", "withdraw", "amend"), *order(g, e))
        want = {(g.id, order(g, e)) for g in gold for e in g.effects}
        found = {(g.id, order(g, e)) for g in gold for e in got[g.id]}
        want_all = {(g.id, whole(g, e)) for g in gold for e in g.effects}
        sure = {(g.id, ends(g, e)) for g in gold for e in got[g.id] if e.agreed and e.number != ALL and e.action in ("replace", "withdraw", "amend")}
        want_ends = {(g.id, ends(g, e)) for g in gold for e in g.effects}
        full = {(g.id, whole(g, e)) for g in gold for e in got[g.id]}
        sure_full = {(g.id, whole(g, e)) for g in gold for e in got[g.id] if e.agreed}
        print(f"{label}: orders named {len(want & found)} of {len(want)}, every field {len(want_all & full)} of {len(want_all)} "
              f"(agreed {len(want_all & sure_full)}), agreed changes in the hand list {len(sure & want_ends)} of {len(sure)}")


if __name__ == "__main__":
    try:
        main()
    except NotSaved as e:
        sys.exit(f"Not finished: {e}")
