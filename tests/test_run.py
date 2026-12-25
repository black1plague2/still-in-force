"""The whole path with a stand in for the model: read, link, answer, score, then print again with no model."""
import io
import json
import re
import sys
import urllib.error
from datetime import date as D
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
import run as runner
from still_in_force import prompts
from still_in_force.ledger import REPLACE, WITHDRAW, Effect, Ledger, Order
from still_in_force.methods import METHODS, ask, label
from still_in_force.model import Patram
from still_in_force.records import gold_orders, psv, titles, topics
from still_in_force.scoring import is_holdout
from still_in_force.search import PageSearch

GOLD = {o.id: o for o in gold_orders(ROOT / "eval/gold_orders.psv", topics(ROOT / "data/orders_files.csv"))}
FILES = ["doe_188", "doe_191", "doe_213", "doe_214", "doe_215"]
TEXT = {"doe_188": "travel claim retirement 180 days tour 60 days", "doe_191": "travel claim retirement 60 days treasury cash section",
        "doe_213": "laptop taxes exclusive clarification", "doe_214": "laptop price 80000", "doe_215": "laptop price 70000"}


class StandIn:
    def ask(self, prompt, image=None, max_tokens=0, label=""):
        name = label.split()[0]
        doc = label.split()[-1].split(":")[0]
        if name == "text":
            return TEXT[doc] + " in supersession"
        if name == "header":
            return json.dumps({"number": GOLD[doc].number, "date": GOLD[doc].dated.strftime("%d.%m.%Y")})
        if name in ("changes_a", "changes_b"):
            return json.dumps({"changes": [] if not label.endswith(":1") else [
                {"action": e.action, "order_number": e.number, "order_date": str(e.dated), "paragraphs": [e.para] if e.para else []}
                for e in GOLD[doc].effects]})
        first = re.search(r"\[(doe_\d+:\d+)\]", prompt)
        return json.dumps({"status": "answered", "answer": "180 days", "source": first[1] if first else ""})


class Silent:
    def ask(self, *a, **k):
        raise AssertionError("a report from saved replies must not call the model")


@pytest.mark.skipif(not (Path(__file__).parents[1] / "data/pdfs/doe_215.pdf").exists(), reason="needs the orders: python scripts/fetch_orders.py")
def test_whole_path(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.Run, "picture", lambda self, d, p: b"x")
    r = runner.Run(tmp_path, StandIn(), FILES, workers=1)
    score = r.link_score()
    assert score["printed_date_right"] == 5 and score["all_fields_right"] == score["links"] == score["agree_right"]
    marks = r.answers()
    p01 = {m: next(x for x in marks[m] if x["id"] == "P01") for m in METHODS}
    assert all(v["right"] for v in p01.values()) and p01["ledger"]["cited"]
    assert "used a dead rule" in runner.table(marks)
    assert set(marks) == {"pdf text", *METHODS}
    assert (tmp_path / "runs/pdf_text.json").exists()
    again = runner.Run(tmp_path, Silent(), FILES, workers=1)
    assert again.link_score() == score


def test_ledger_never_shows_a_replaced_order(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.Run, "picture", lambda self, d, p: b"x")
    from still_in_force.methods import ask, label
    r = runner.Run(tmp_path, StandIn(), FILES, workers=1)
    pages, book = r.pages(), runner.Ledger(r.orders()[0])
    qs = {q["id"]: q for q in r.questions(False)}
    opened = lambda m, i: {p.split(":")[0] for p in ask(m, qs[i], pages, PageSearch(pages, r.title), book, StandIn(), runner.TODAY, picture=r.picture)["pages"]}
    assert "doe_215" not in opened("ledger", "N01") and "doe_214" in opened("ledger", "N01")
    assert "doe_215" in opened("plain", "N01")      # plain search does open it
    assert "paragraph 1 changed by doe_188" in label(("doe_191", 1), "ledger", book, runner.TODAY)


def test_open_and_holdout_do_not_overlap():
    r = runner.Run(model=Silent())
    a, b = r.questions(False), r.questions(True)
    assert len(a) + len(b) == 120 and 30 <= len(b) <= 50 and not {q["id"] for q in a} & {q["id"] for q in b}


def test_prompts_are_filled():
    p = prompts.answer_prompt("ledger", "How long?", "2020-01-01", "[x:1]")
    assert "as things stood on 2020-01-01" in p and '{"status"' in p and "{question}" not in p


def test_a_report_never_runs_the_model_even_when_it_is_connected(monkeypatch, capsys):
    monkeypatch.setenv("PATRAM_URL", "http://must.not.be.called")
    monkeypatch.setattr(sys, "argv", ["run.py", "report"])
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    seen = []
    monkeypatch.setattr(runner.Run, "link_score", lambda self: {})
    monkeypatch.setattr(runner.Run, "pages", lambda self: {})
    monkeypatch.setattr(runner.Run, "removals", lambda self: {})
    monkeypatch.setattr(runner.Run, "orders", lambda self: ([], []))

    def answers(self, holdout=False):
        seen.append((holdout, self.model.url))
        if holdout:
            self.model.ask("x")
        return {m: [dict(kind="k", chain="c", right=True, cited=True, dead_rule=False, wrongly_refused=False, hedged=False, answerable=True, dated=False, id="x")] for m in METHODS}
    monkeypatch.setattr(runner.Run, "answers", answers)

    def public_report(run, questions):
        seen.append(("public", run.model.url))
        run.model.ask("x")
    monkeypatch.setattr("public.report", public_report)
    runner.main()
    assert seen == [(False, ""), (True, ""), ("public", "")] and capsys.readouterr().out.count("not run yet") == 2


def test_a_dead_paragraph_is_never_labelled_as_simply_standing():
    old = Order("old", "1/2018", D(2018, 1, 1), bundle_from=3)
    new = Order("new", "2/2021", D(2021, 1, 1), [Effect(REPLACE, "1/2018", D(2018, 1, 1), "4"), Effect(WITHDRAW, "1/2018", D(2018, 1, 1), "5"),
                                                 Effect(REPLACE, "9/2010", D(2010, 1, 1))])
    book = Ledger([old, new])
    text = label(("old", 1), "ledger", book, D(2022, 1, 1))
    assert "paragraph 4 replaced by new" in text and "paragraph 5 withdrawn by new" in text and "same file" not in text
    assert "copied into the same file" in label(("old", 3), "ledger", book, D(2022, 1, 1))
    # what it replaced is dead anyway, so a missing one is not worth a refusal
    assert "NOT IN THESE PAPERS" not in label(("new", 1), "ledger", book, D(2022, 1, 1))
    new.effects[0].para, new.effects[0].agreed = "", False
    assert "MAY BE REPLACED" in label(("old", 1), "ledger", Ledger([old, new]), D(2022, 1, 1))


def test_a_missing_middle_order_is_noticed_without_false_doubts():
    import evidence
    files = ROOT / "data/orders_files.csv"
    orders = gold_orders(ROOT / "eval/gold_orders.psv", topics(files), titles(files))
    gone = evidence.taken_away(orders)
    assert (sum(ok for _, ok in gone), len(gone)) == (7, 10)
    assert evidence.false_doubts(orders, [q for q in psv(ROOT / "eval/questions.psv") if q["source"]]) == 0


def test_removal_cases_use_open_questions_only():
    held = {q["id"] for q in psv(ROOT / "eval/questions.psv") if is_holdout(q)}
    assert not held & {r["question"] for r in psv(ROOT / "eval/removals.psv")}


def test_a_long_prompt_that_is_refused_is_tried_with_fewer_pages():
    pages = {(f"doe_{i:03d}", 1): "laptop price " + "word " * 2000 for i in range(20)}
    sizes = []
    class Small:
        def ask(self, prompt, **k):
            sizes.append(len(prompt))
            return "" if len(prompt) > 35_000 else '{"status": "not_in_papers"}'
    out = ask("long", dict(id="x", question="laptop price", as_of=""), pages, PageSearch(pages), Ledger([]), Small(), D(2026, 12, 23))
    assert out["status"] == "not_in_papers" and len(sizes) == 2


class Door:
    """Answers like a server, from a list of codes."""
    def __init__(self, *codes):
        self.codes, self.tokens = list(codes), []
    def __call__(self, req, timeout=0):
        self.tokens.append(req.headers.get("Authorization"))
        code = self.codes.pop(0)
        if code == 200:
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "length"}]}).encode())
        if code == 0:
            raise OSError("connection lost")
        raise urllib.error.HTTPError(req.full_url, code, "", {}, io.BytesIO(b"too long"))


def test_one_bad_request_does_not_stop_a_paid_run(tmp_path, monkeypatch):
    def reader(*codes):
        m, door = Patram(tmp_path / f"{codes}.jsonl", "http://x", "old"), Door(*codes)
        m.pauses = (0, 0)
        monkeypatch.setattr("urllib.request.urlopen", door)
        return m, door
    m, _ = reader(400)
    assert m.ask("a") == "" and "too long" in m.saved.read_text()
    m, _ = reader(503, 0, 200)
    assert m.ask("a", label="text x:1") == "ok" and m.cut == {"text x:1"} == Patram(m.saved, "").cut
    m, _ = reader(503, 503, 503)
    with pytest.raises(OSError):
        m.ask("a")
    m, door = reader(401, 200)
    m.token_command = "echo new"
    assert m.ask("a") == "ok" and door.tokens == ["Bearer old", "Bearer new"]


def test_the_fence_around_a_page_is_taken_off_but_not_one_inside_it():
    from run import unwrap
    assert unwrap("```markdown\nNo. 1\n\n3. Rs. 50\n```") == "No. 1\n\n3. Rs. 50"
    assert unwrap("```markdown\ncut off here") == "cut off here"
    assert unwrap("a\n```x```\nb") == "a\n```x```\nb" and unwrap("") == ""


def test_answers_can_be_asked_from_page_pictures_and_the_saved_reply_is_found_again(tmp_path):
    from still_in_force.methods import ask
    from still_in_force.model import Patram
    q = dict(id="P01", question="travel claim retirement", as_of="")
    orders = [GOLD["doe_188"], GOLD["doe_191"]]
    pages = {(o.id, 1): TEXT[o.id] for o in orders}
    sent = []
    model = Patram(tmp_path / "r.jsonl", url="http://x")
    model.send = lambda body: sent.append(json.loads(body)) or {"message": {"content": "180 days. [doe_188:1]"}}
    go = lambda m: ask("ledger", q, pages, PageSearch(pages), runner.Ledger(orders), m, runner.TODAY, "plain", lambda d, p: d.encode())
    said = go(model)
    kinds = [c["type"] for c in sent[0]["messages"][0]["content"]]
    assert kinds[-1] == "text" and kinds.count("image_url") == len(said["pages"]) and TEXT["doe_188"] not in sent[0]["messages"][0]["content"][-1]["text"]
    assert (said["status"], said["source"]) == ("answered", "doe_188:1")
    assert go(Patram(tmp_path / "r.jsonl", url="")) == said and len(sent) == 1


def test_one_page_at_a_time_takes_the_answer_from_an_order_in_force(tmp_path):
    from still_in_force.methods import ask
    from still_in_force.prompts import is_yes_no, page_prompt
    asked = []

    class OnePage:
        def ask(self, prompt, image=None, max_tokens=0, label=""):
            asked.append((label, prompt))
            if label.startswith("choose"):
                return "B"
            return {"doe_188": "180 days.", "doe_191": "60 days."}[label.split()[-1].split(":")[0]]
    orders = [GOLD["doe_188"], GOLD["doe_191"]]
    pages = {(o.id, 1): TEXT[o.id] for o in orders}
    q = dict(id="P01", question="travel claim retirement", as_of="")
    go = lambda m, form: ask(m, q, pages, PageSearch(pages), runner.Ledger(orders), OnePage(), runner.TODAY, form)
    first = go("plain", "page")
    assert first["status"] == "answered" and first["source"].endswith(":1") and not any(a.startswith("choose") for a, _ in asked)
    second = go("plain", "page choose")
    assert second["source"] != first["source"] and "\nB. order " in asked[-1][1] and "[doe_" not in asked[-1][1]
    assert go("newest", "page")["source"] == "doe_188:1"
    assert is_yes_no("On 1 January 2019, did it include taxes?") and is_yes_no("He has a car. Can a second car be given?")
    assert not is_yes_no("What is the limit?") and "Yes or No" not in page_prompt("What is the limit?", "", None)


def test_the_day_asked_about_is_left_to_code_and_other_dates_stay():
    from still_in_force.prompts import without_day
    from still_in_force.records import read_answer
    assert without_day("On 1 January 2019, did the ceiling include taxes?", "2019-01-01") == "Does the ceiling include taxes?"
    assert without_day("What was the rate on 1 March 2026?", "2026-03-01") == "What is the rate?"
    assert without_day("What is the rate today for X?", "") == "What is the rate for X?"
    assert "31 March 2020" in without_day("What is used for one who retired on 31 March 2020?", "")
    said = read_answer("Words: | X | 7,200 + DA |\nAnswer: Rs 7,200 plus dearness allowance.")
    assert (said["status"], said["answer"]) == ("answered", "Rs 7,200 plus dearness allowance.")
    assert read_answer("Words: none\nAnswer: I don't know.")["status"] == "not_in_papers"
    assert read_answer("Rs.1800+ DA thereon\nI don't know.", after_words=True)["status"] == "not_in_papers"
    assert read_answer("the rate is raised from 455% to 466%\n466% of Basic Pay.", after_words=True)["answer"] == "466% of Basic Pay."


def test_all_pages_in_one_question_really_gets_all_that_fit(tmp_path):
    from still_in_force.methods import ask
    pages = {("doe_188", n): f"travel claim page {n}" for n in range(1, 21)}
    sent = []

    class One:
        def ask(self, prompt, image=None, max_tokens=0, label=""):
            sent.append((prompt, image))
            return "I don't know."
    ask("long", dict(id="Z", question="travel claim", as_of=""), pages, PageSearch(pages), runner.Ledger([GOLD["doe_188"]]), One(), runner.TODAY, "page", lambda d, p: b"x")
    assert len(sent) == 1 and sent[0][1] is None and sum(f"travel claim page {n}\n" in sent[0][0] + "\n" for n in range(1, 21)) == 20


def test_nothing_frozen_has_changed():
    import hashlib
    for line in (ROOT / "eval/FROZEN.sha256").read_text(encoding="utf8").splitlines()[1:]:
        want, name = line.split()
        assert hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == want, name
