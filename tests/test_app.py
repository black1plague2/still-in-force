"""The app with hand written answers, and once end to end with a stand in reader."""
import json
import re
import sys
import time
from datetime import date as D
from pathlib import Path

import fitz
import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("still_app", ROOT / "app/server.py")
web = importlib.util.module_from_spec(spec)
sys.modules["still_app"] = web
spec.loader.exec_module(web)
http = TestClient(web.app)
LAPTOP = "What is the most a laptop for an officer may cost?"


@pytest.fixture(autouse=True)
def not_connected(monkeypatch):
    monkeypatch.setattr(web, "patram_pages_saved", lambda: False)
    real = web.main_desk
    real.cache_clear()
    monkeypatch.setattr(web.main_desk().run.model, "url", "")
    yield
    real.cache_clear()


def ask(q, on=None):
    return http.get("/api/answer", params={"q": q} | ({"on": on} if on else {})).json()


@pytest.mark.parametrize("on,status,words,stamp", [
    ("2015-01-01", "chain_incomplete", "", None),
    ("2017-01-01", "answered", "70,000", "in_force_then"),
    ("2019-01-01", "answered", "80,000", "in_force_then"),
    ("2021-01-01", "chain_incomplete", "", None),
    ("2024-01-01", "answered", "1,00,000", "in_force_then"),
    ("2026-12-01", "answered", "1,50,000", "in_force")])
def test_the_laptop_rule_follows_the_date(on, status, words, stamp):
    a = ask(LAPTOP, on)
    assert a["status"] == status and words in a["answer"] and (a["stamp"] or {}).get("kind") == stamp and a["stand_in"]


def test_the_gap_names_the_missing_order_and_the_last_known_rule():
    a = ask(LAPTOP, "2021-01-01")
    assert a["missing"][0]["dated"] == "2020-03-27" and a["missing"][0]["cited_in"]["doc"] == "doe_212"
    assert "80,000" in a["last_known"]["answer"] and a["answer"] == "" and a["source"] is None
    assert [s["state"] for s in a["chain"]] == ["replaced", "unsure", "stands", "not_yet", "not_yet"]


def test_part_change_and_its_newer_sister():
    tour = ask("How long does an employee have to submit a travel claim for a tour?")
    assert tour["stamp"] == {"kind": "changed_in_part"}
    assert [s["doc"] for s in tour["chain"]] == ["doe_191", "doe_188"]
    assert tour["chain"][1]["did"][0] | {"action": "amend", "paragraph": "1", "verified": True} == tour["chain"][1]["did"][0]
    assert "180" in ask("How long does a retired employee have to claim the retirement journey?")["answer"]


def test_wrong_number_in_a_citation_is_shown_as_unverified_with_words():
    step = next(s for s in ask(LAPTOP)["chain"] if s["doc"] == "doe_214")
    assert not step["did"][0]["verified"] and "does not match" in step["did"][0]["reason"]


def test_a_question_nobody_wrote_down_is_not_answered():
    a = ask("What is the boiling point of water?")
    assert a["status"] == "not_connected" and a["answer"] == "" and len(a["suggestions"]) == 3


def test_every_saved_answer_is_shown_with_its_page_and_none_is_held_out():
    from still_in_force.records import psv
    from still_in_force.scoring import is_holdout
    held = {q["question"] for q in psv(ROOT / "eval/questions.psv") if is_holdout(q)}
    for e in web.STAND_IN["questions"]:
        assert e["question"] not in held
        for a in e.get("answers", []):
            assert http.get(f"/page/{a['doc']}/{a['page']}.jpg?w=200").status_code == 200


def test_pages_outside_the_papers_cannot_be_opened():
    for path in ("/page/doe_999/1.jpg", "/page/doe_211/99.jpg", "/page/..%2F..%2FBRIEF/1.jpg"):
        assert http.get(path).status_code == 404


def pdf(text, pages=1):
    f = fitz.open()
    for i in range(pages):
        f.new_page().insert_text((72, 72), f"{text} page {i + 1}")
    return f.tobytes()


def test_own_orders_need_a_connected_reader():
    r = http.post("/api/orders", files=[("files", ("a.pdf", pdf("x"), "application/pdf"))])
    assert r.status_code == 503 and "not connected" in r.json()["detail"]


def test_own_orders_end_to_end_with_a_stand_in_reader(monkeypatch, tmp_path):
    """The reader is pretend, the rest is real: upload, pages, dates, links, ledger, answer, page."""
    monkeypatch.setattr(web, "ROOT", tmp_path)
    monkeypatch.setattr(web, "PICTURES", tmp_path / "pictures")

    class Reader:
        url, token = "http://stand.in", ""

        def ask(self, prompt, image=None, max_tokens=0, label=""):
            name, _, where = label.partition(" ")
            new = where.startswith("own_002")
            if name == "text":
                return "The fee is Rs 90. In supersession of 1/2020" if new else "The fee is Rs 50."
            if name == "header":
                return json.dumps({"number": "2/2024" if new else "1/2020", "date": "01.02.2024" if new else "01.02.2020"})
            if name.startswith("changes"):
                return json.dumps({"changes": [{"action": "replace", "order_number": "1/2020", "order_date": "01.02.2020", "paragraphs": []}] if new else []})
            if name == "place":
                assert image[:4] == b"\x89PNG"
                return '{"first_words": "The fee is Rs 90.", "top": 500, "bottom": 560}'
            assert label == "page app own_002:1", "the replaced order must not reach the answer step"
            assert image()[0][:4] == b"\x89PNG"
            return "Rs 90"
    monkeypatch.setattr(web.main_desk().run, "model", Reader())
    r = http.post("/api/orders", files=[("files", ("old.pdf", pdf("old"), "application/pdf")), ("files", ("new.pdf", pdf("new"), "application/pdf")),
                                        ("files", ("notes.pdf", b"hello", "application/pdf"))]).json()
    end = time.time() + 20
    while (j := http.get(f"/api/orders/{r['papers']}").json())["state"] == "reading" and time.time() < end:
        time.sleep(0.1)
    assert j["state"] == "done", j
    assert j["files"][2]["problem"] == "This is not a PDF we can open."
    a = http.get("/api/answer", params={"q": "What is the fee?", "papers": r["papers"]}).json()
    assert a["answer"] == "Rs 90" and a["stamp"]["kind"] == "in_force" and not a["stand_in"]
    assert [s["state"] for s in a["chain"]] == ["replaced", "stands"]
    # the answer comes first; where it stands on the page is a second, separate question
    assert a["source"]["mark"] is None
    assert http.get("/api/mark", params={"q": "What is the fee?", "papers": r["papers"]}).json()["mark"] == [0.496, 0.564]
    assert http.get("/api/wanted", params={"papers": r["papers"]}).json()["orders"] == []
    assert http.get(f"/page/own_002/1.jpg?papers={r['papers']}&w=200").status_code == 200


def test_an_answer_without_a_real_page_is_not_shown():
    out = web.main_desk().dress({"status": "answered", "answer": "Rs 5", "source": "doe_998:1"}, web.date.today())
    assert out["status"] == "unreadable" and out["answer"] == ""


@pytest.mark.parametrize("reply,mark", [
    ('{"first_words": "own order page 1", "top": 900, "bottom": 940}', "exact"),   # the PDF has these words near the top
    ('{"first_words": "own words never printed", "top": 100, "bottom": 140}', None),
    ('{"first_words": "own order page 1", "top": 100, "bottom": 990}', None),
    ('{"first_words": "own order page 1", "top": 300, "bottom": 200}', None),
    ("{}", None), ("I cannot find it", None)])
def test_a_place_that_cannot_be_checked_gives_no_mark(tmp_path, reply, mark):
    (tmp_path / "own_001.pdf").write_bytes(pdf("own order"))

    class Reader:
        def ask(self, *a, **k):
            return reply
    run = web.Run(root=tmp_path, pdfs=tmp_path, topic={"own_001": "x"}, model=Reader())
    desk = web.Desk(run, web.Ledger([]), {}, {("own_001", 1): "own order page 1"})
    got = desk.place("q", {"source": "own_001:1", "answer": "x"})
    assert got is None if mark is None else got[0] < 0.1 and got[1] - got[0] < 0.06


def test_browsers_never_mix_an_old_screen_with_a_new_server():
    for path in ("/", "/app.js", "/style.css"):
        assert http.get(path).headers["cache-control"] == "no-cache"


def test_what_the_app_asks_never_lands_in_the_published_results(tmp_path):
    model = web.main_desk().run.model
    assert "runs" not in model.saved.relative_to(ROOT).parts
    own = web.keep_apart(model, tmp_path)
    assert own.saved == tmp_path / "replies.jsonl" and own is not model


def test_the_wanted_list_names_the_days_nobody_can_answer():
    orders = http.get("/api/wanted").json()["orders"]
    laptop = next(o for o in orders if o["dated"] == "2020-03-27")
    assert laptop["ended"] and laptop["until"] == "2023-07-21" and [c["doc"] for c in laptop["cited_by"]] == ["doe_212"]
    base = next(o for o in orders if o["dated"] == "2017-07-13")      # the travel rules themselves: still at work, and not here
    assert not base["ended"] and orders.index(base) < orders.index(laptop)
    assert all(o["cited_by"] for o in orders)
    assert "19030/1/2017" in base["number"] and not any("even" in o["number"].lower() for o in orders)


def test_opening_the_page_does_not_wake_a_server_that_costs_money(monkeypatch):
    model = web.copy.copy(web.main_desk().run.model)
    model.url = "https://patram-server.example.run.app"
    monkeypatch.setattr(web.main_desk().run, "model", model)
    monkeypatch.setattr(web, "reader", dict(asking=0, replied=0.0))
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    assert http.get("/api/patram").json()["state"] == "asleep"
    web.reader["asking"] = 1
    assert http.get("/api/patram").json()["state"] == "waking"
    web.reader["replied"] = time.time()
    assert http.get("/api/patram").json()["state"] == "ready"


@pytest.mark.skipif(not (Path(__file__).parents[1] / "data/pdfs/doe_215.pdf").exists(), reason="needs the orders: python scripts/fetch_orders.py")
def test_first_questions_work_for_a_judge_with_no_gpu_on_any_later_day(monkeypatch, tmp_path):
    """Patram's replies are saved for each stretch between orders. Nothing depends on the day the judge looks."""
    real = web.main_desk()
    asked = []

    class Reader:
        url, token = "http://stand.in", ""

        def ask(self, prompt, image=None, max_tokens=0, label=""):
            asked.append(label)
            if label.startswith("place"):
                return "{}"
            return "from " + label.split()[-1].replace(":", " page ")
    pages = {("doe_211", 1): "laptop officer cost 150000", ("doe_212", 1): "laptop officer cost 100000", ("doe_214", 1): "laptop officer cost 80000", ("doe_215", 1): "laptop officer cost 70000"}
    desk = web.Desk(web.copy.copy(real.run), real.book, real.title, pages)
    desk.run.model = Reader()
    monkeypatch.setattr(web, "main_desk", lambda: desk)
    monkeypatch.setattr(web, "FIRST", tmp_path)
    monkeypatch.setitem(web.STAND_IN, "questions", [e for e in web.STAND_IN["questions"] if "laptop" in e["question"]][:1])
    web.save_first()
    desk.first, desk.run.model = json.loads((tmp_path / "answers.json").read_text(encoding="utf8")), None      # no model from here on
    said = lambda on: desk.answer(web.STAND_IN["questions"][0]["question"], D.fromisoformat(on), D(2027, 1, 30))
    assert said("2017-05-05")["source"]["doc"] == "doe_215" and said("2019-05-05")["source"]["doc"] == "doe_214"
    assert said("2021-05-05")["status"] == "chain_incomplete"
    assert said("2024-05-05")["source"]["doc"] == "doe_212" and said("2027-01-30")["source"]["doc"] == "doe_211"
    assert (tmp_path / "doe_211_1.jpg").exists() and len(asked) < 30


def test_a_later_order_that_replaces_everything_makes_the_stamp_unsure():
    from types import SimpleNamespace as N
    desk = web.Desk.__new__(web.Desk)
    desk.book = N(links=[], orders={})
    s = N(in_force=True, maybe_replaced_by=[N(target=None)], perhaps_replaced_by_missing=[], see_also=[], changed_by=[])
    assert desk.stamp("doe_006", s, D(2026, 12, 24)) == {"kind": "not_sure"}


def test_warnings_read_like_sentences():
    desk = web.Desk.__new__(web.Desk)
    desk.book = type("B", (), {"orders": {}})()
    assert desk.name_orders("link from doe_111 is not verified (linked)") == "We could not make certain what doe_111 changed here."


def test_a_fresh_copy_answers_from_patram_and_not_by_hand(tmp_path):
    """Someone who starts the app first, before reproduce.py, has only the one file with saved replies."""
    import shutil
    import subprocess
    if not (web.ROOT / "runs/patram_replies.jsonl").exists():
        pytest.skip("no saved replies here")
    for part in ("app", "src", "eval"):
        shutil.copytree(web.ROOT / part, tmp_path / part, ignore=shutil.ignore_patterns("__pycache__"))
    for part in ("data", "runs"):
        (tmp_path / part).mkdir()
        for f in (web.ROOT / part).iterdir():
            if f.is_file():
                shutil.copy(f, tmp_path / part)
    said = subprocess.run([sys.executable, "-X", "utf8", "-c", "import server; print(server.info()['stand_in'], len(server.main_desk().first))"],
                          cwd=tmp_path / "app", capture_output=True, text=True, timeout=300)
    assert said.stdout.split() == ["False", "6"], said.stderr[-800:]
