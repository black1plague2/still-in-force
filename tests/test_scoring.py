import sys
from datetime import date as D
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
from still_in_force.ledger import *  # noqa
from still_in_force.records import effects_from, gold_orders, merge_reads, psv, read_date, topics
from still_in_force.scoring import difference, interval, mark, wilson
from still_in_force.search import PageSearch

QS = psv(ROOT / "eval/questions.psv")
Q = {q["id"]: q for q in QS}


def say(q, **k):
    base = dict(status="answered", answer=q["answer"], source=q["source"].split(",")[0], missing_date=q["missing"])
    if q["kind"] in ("not_in_papers", "chain_incomplete"):
        base["status"] = q["kind"]
    return base | k


@pytest.mark.parametrize("q", QS, ids=lambda q: q["id"])
def test_every_label_marks_its_own_answer_right(q):
    m = mark(q, say(q))
    assert m["right"] and m["cited"] and not m["dead_rule"]


@pytest.mark.parametrize("q", [q for q in QS if q["stale"]], ids=lambda q: q["id"])
def test_every_old_value_is_marked_as_a_dead_rule(q):
    for old in q["stale"].split("~"):
        m = mark(q, say(q, status="answered", answer=old.lstrip("^")))
        assert m["dead_rule"] and not m["right"], old


def test_marking_edges():
    assert mark(Q["P03"], say(Q["P03"], answer="Rs 10 lakh"))["right"]
    assert mark(Q["C08"], say(Q["C08"], answer="0.30"))["dead_rule"]
    assert mark(Q["N12"], say(Q["N12"], answer="10 per cent"))["right"]
    assert not mark(Q["P01"], say(Q["P01"], answer="1180 days"))["right"]
    m = mark(Q["P01"], say(Q["P01"], source="doe_191:1"))
    assert m["right"] and not m["cited"]
    assert mark(Q["P01"], say(Q["P01"], status="not_in_papers"))["wrongly_refused"]
    assert not mark(Q["P01"], None)["right"]


def test_rupees_as_people_print_them():
    for s in ("Rs.1,50,000/-", "Rs. 1,50,000", "₹1,50,000", "Rs.150000/- plus taxes", "1.5 lakh", "INR 1,50,000"):
        assert mark(Q["N01"], say(Q["N01"], answer=s))["right"], s
    assert not mark(Q["N01"], say(Q["N01"], answer="Rs 2.150000"))["right"]
    assert not mark(Q["N01"], say(Q["N01"], answer="one lakh fifty thousand"))["dead_rule"]


def test_a_list_of_old_and_new_values_is_no_answer_but_history_is_fine():
    m = mark(Q["N01"], say(Q["N01"], answer="Rs 70,000 or 80,000 or 1,00,000 or 1,50,000 depending on the order"))
    assert m["hedged"] and not m["right"] and not m["cited"] and not m["dead_rule"]
    for s in ("63%, raised from 60%", "63% (was 60%)", "63%, not 60%", "63% instead of the earlier rate of 60%", "raised from 60% to 63%"):
        assert mark(Q["N16"], say(Q["N16"], answer=s))["right"], s
    assert not mark(Q["N16"], say(Q["N16"], answer="60% or 63%"))["right"]


def test_a_page_counts_as_cited_with_or_without_brackets():
    for s in ("[doe_188:1]", "doe_188:1, doe_191:1", "doe_188:1"):
        assert mark(Q["P01"], say(Q["P01"], source=s))["cited"], s


def test_side_by_side_and_plain_counts():
    row = lambda i, c, r: dict(id=i, chain=c, right=r)
    d = difference([row(1, "a", True), row(2, "b", True), row(3, "b", False)], [row(1, "a", False), row(2, "b", True), row(3, "b", True)], "right")
    assert (d["won"], d["lost"], d["gap"]) == (1, 1, 0) and d["low"] <= 0 <= d["high"]
    low, high = wilson(31, 40)
    assert round(low, 2) == 0.62 and round(high, 2) == 0.88


def test_dates():
    assert read_date("15th June, 2021") == read_date("15.06.2021") == read_date("June 15, 2021") == D(2021, 6, 15)
    assert read_date("July, 2023") is None and read_date("31.02.2020") is None
    assert read_date("No.19030/1/2017-E.IV dated 13.07.2017") == D(2017, 7, 13)
    assert read_date("19030/1/2017-E.IV") is None and read_date("l5.6.2021") is None
    assert read_date("13th March 2018 and 1.4.2019") == D(2018, 3, 13) and read_date("dated the 5th day of May 2020") == D(2020, 5, 5)
    assert read_date("New Delhi, the 20 February, 2018") == D(2018, 2, 20) and read_date("2021-06-15") == D(2021, 6, 15)


def test_reads_model_reply_and_flags_disagreement():
    a = effects_from('Here: ```{"changes":[{"action":"amend","order_number":"even number","order_date":"13.03.2018","paragraphs":["1"]}]}```', 1)
    b = effects_from('{"changes":[{"action":"amend","order_number":"even number","order_date":"18.03.2018","paragraphs":["1"]}]}', 1)
    assert [e.agreed for e in merge_reads(a, a)] == [True]
    assert [e.agreed for e in merge_reads(a, b)] == [False, False]
    assert effects_from("sorry", 1) == [] and effects_from('{"changes":[{"action":"eat"}]}', 1) == []
    both = effects_from('{"changes":[{"action":"replace","order_number":"1/2018","order_date":"13.03.2018","paragraphs":[],"all_earlier_orders":true}]}', 1)
    assert [(e.number, e.dated) for e in both] == [(ALL, None), ("1/2018", D(2018, 3, 13))]


def test_ledger_on_the_hand_read_orders():
    orders = gold_orders(ROOT / "eval/gold_orders.psv", topics(ROOT / "data/orders_files.csv"))
    book = Ledger(orders)
    dead = {i for i in book.orders if not book.standing(i).in_force}
    assert {"doe_212", "doe_214", "doe_215", "doe_032", "doe_173", "doe_113", "doe_196"} <= dead
    assert not dead & {"doe_211", "doe_029", "doe_030", "doe_031", "doe_188", "doe_191", "doe_168", "doe_153", "doe_109"}
    # the compendium on double rates says "all earlier instructions" but must not silently end the main rate order
    assert book.standing("doe_168").in_force and book.standing("doe_168").maybe_replaced_by
    missing = {k.effect.dated for k in book.missing()}
    assert {D(2017, 7, 13), D(2018, 3, 26), D(2020, 3, 27), D(2016, 1, 5), D(2008, 8, 29), D(2014, 9, 19)} <= missing
    march = lambda i: book.standing(i, on=D(2026, 3, 1)).in_force
    assert march("doe_034") and not march("doe_037") and not march("doe_029")


def test_search_and_interval():
    s = PageSearch({("a", 1): "travel claim within 60 days", ("b", 1): "laptop price", ("c", 1): ""})
    assert s.top("time limit for travel claims", 5) == [("a", 1)]
    rows = [dict(chain="x", right=True), dict(chain="y", right=False)]
    assert interval(rows, "right") == (0.5, 0.0, 1.0)
