"""Cases taken from real Department of Expenditure orders, read by eye."""
import sys
from datetime import date as D
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from still_in_force.ledger import *  # noqa: E402,F403
from still_in_force.ledger import covers, norm_number  # noqa: E402


def laptops():
    return Ledger([
        Order("2016", "F. No. 8(64)/2016-E.II(A)", D(2016, 9, 27)),
        # the real 2018 order cites the 2016 one as 08(64)/2017
        Order("2018", "F.No. 08(34)/2017-E.II(A)", D(2018, 2, 20), [Effect(REPLACE, "08(64)/2017-E.II(A)", D(2016, 9, 27))]),
        Order("tax", "No. 03(13)/2018-E.II(A)", D(2018, 10, 22), [Effect(CLARIFY, "08(34)/2017-E.II(A)", D(2018, 2, 20), "2(i)")]),
        Order("2023", "F.No. 03(20)/2022-E.II(A)", D(2023, 7, 21), [
            Effect(REPLACE, "08(34)/2017-E.II(A)", D(2018, 2, 20)), Effect(REPLACE, "3(6)/2020-E.II(A)", D(2020, 3, 27))]),
        Order("2026", "No. 03(20)/2022-E.II(A)", D(2026, 11, 10), [Effect(REPLACE, "03(20)/2022-E.II(A)", D(2023, 7, 21))]),
    ])


def test_file_numbers_written_differently_are_equal():
    assert norm_number("F.No. 03(1)/E-IIA/2009") == norm_number("3(1)/E.IIA/2009")
    assert norm_number("OM No.18(23)/E.Coord-2021") == norm_number("No. 18(23)/E.Coord/2021")
    assert norm_number("8(64)/2016-E.II(A)") != norm_number("8(64)/2017-E.II(A)")


def test_wrong_number_in_the_real_order_is_linked_by_date_and_flagged():
    s = laptops().standing("2016")
    assert not s.in_force
    assert s.changed_by[0].state == NUMBER_DIFFERS
    assert s.warnings


def test_only_the_last_laptop_order_is_in_force():
    book = laptops()
    assert [i for i in book.orders if book.standing(i).in_force] == ["2026"]
    assert [k.target for k in book.standing("tax").ended_with] == ["2018"]
    assert book.standing("tax", on=D(2019, 1, 1)).in_force
    assert [k.effect.dated for k in book.missing()] == [D(2020, 3, 27)]


def test_as_of_a_past_day():
    s = laptops().standing("2018", "2(i)", on=D(2019, 1, 1))
    assert s.in_force and s.see_also[0].source == "tax"


def test_part_change_leaves_the_rest_alone():
    book = Ledger([
        Order("july", "No.21/5/2017-E.II(B)", D(2017, 7, 7), starts=D(2017, 7, 1)),
        Order("aug", "No.21/5/2017-E.II(B)", D(2017, 8, 2), [Effect(AMEND, "even number", D(2017, 7, 7), "1")], D(2017, 7, 1)),
    ])
    assert [k.source for k in book.standing("july", "1").changed_by] == ["aug"]
    rest = book.standing("july", "3(g)")
    assert rest.in_force and not rest.changed_by and not rest.see_also


def test_same_number_other_date_is_missing_not_guessed():
    # many travel orders share 19030/1/2017-E.IV; the base order of 13.07.2017 is not in the papers
    book = Ledger([
        Order("claims", "No. 19030/1/2017-E.IV", D(2018, 3, 13)),
        Order("grant", "No.19030/1/2017- E.IV", D(2022, 1, 6), [Effect(AMEND, "even No.", D(2017, 7, 13), "4(ii)(a)")]),
    ])
    assert book.links[0].state == MISSING
    assert not book.standing("claims", "1").changed_by


def test_misread_number_among_same_day_orders_is_not_guessed():
    same_day = [Order(k, f"1/1({k})/2026-E.II(B)", D(2026, 4, 22)) for k in ("i", "ii", "iii")]
    new = Order("new", "1/2(iii)/2026-E.II(B)", D(2026, 10, 29), [Effect(REPLACE, "1/1(iv)/2026-E.II(B)", D(2026, 4, 22))])
    book = Ledger([*same_day, new])
    assert book.links[0].state == AMBIGUOUS
    s = book.standing("iii")
    assert s.in_force and s.warnings


def test_withdrawn_order_and_disagreeing_reads():
    fee = Order("fee", "19024/1/2012-E.IV", D(2013, 10, 10))
    end = Order("end", "No. 19024/1/2012-E-IV", D(2014, 9, 5), [Effect(WITHDRAW, "even number", D(2013, 10, 10), agreed=False)])
    s = Ledger([fee, end]).standing("fee")
    assert s.in_force and s.maybe_replaced_by and "not verified" in s.warnings[0]     # a doubt warns, it never ends an order
    end.effects[0].agreed = True
    assert not Ledger([fee, end]).standing("fee").in_force


def test_when_the_two_reads_disagree_the_harsher_one_does_not_win():
    old = Order("old", "1/2018", D(2018, 1, 1))
    new = Order("new", "2/2021", D(2021, 1, 1), [Effect(REPLACE, "1/2018", D(2018, 1, 1), agreed=False), Effect(CLARIFY, "1/2018", D(2018, 1, 1), agreed=False)])
    s = Ledger([old, new]).standing("old")
    assert s.in_force and [k.source for k in s.maybe_replaced_by] == ["new"]


def test_the_next_serial_number_on_the_same_day_is_another_order():
    # the travel orders of 13.07.2017 really are numbered like this
    first = Order("first", "19030/1/2017-E.IV", D(2017, 7, 13))
    new = Order("new", "19030/5/2020-E.IV", D(2020, 1, 1), [Effect(REPLACE, "19030/2/2017-E.IV", D(2017, 7, 13))])
    book = Ledger([first, new])
    assert book.links[0].target is None and book.standing("first").in_force


def test_a_withdrawn_replacement_leaves_a_warning():
    a, b = Order("a", "1/2018", D(2018, 1, 1)), Order("b", "2/2019", D(2019, 1, 1), [Effect(REPLACE, "1/2018", D(2018, 1, 1))])
    c = Order("c", "3/2020", D(2020, 1, 1), [Effect(WITHDRAW, "2/2019", D(2019, 1, 1))])
    book = Ledger([a, b, c])
    assert "came back" in book.standing("a").warnings[-1] and not book.standing("a", on=D(2019, 6, 1)).warnings


def test_older_order_cannot_change_a_newer_one():
    a = Order("a", "1/2020", D(2020, 1, 1), [Effect(REPLACE, "2/2021", D(2021, 1, 1))])
    s = Ledger([a, Order("b", "2/2021", D(2021, 1, 1))]).standing("b")
    assert s.in_force and s.warnings


@pytest.mark.parametrize("target,para,yes", [
    ("", "2(iv)", True), ("Para 2", "2(iv)", True), ("2(iv)", "2", False), ("2", "22", False), ("para 4 (ii)(a)", "4(ii)(a)", True)])
def test_paragraph_cover(target, para, yes):
    assert covers(target, para) is yes


def test_an_explanation_ends_only_when_everything_it_explains_has_ended():
    base, other = Order("base", "1/2019", D(2019, 1, 1)), Order("other", "2/2019", D(2019, 2, 1))
    note = lambda *e: Order("note", "3/2019", D(2019, 3, 1), list(e))
    new = Order("new", "4/2020", D(2020, 1, 1), [Effect(REPLACE, "1/2019", D(2019, 1, 1))])
    on_base, on_other = Effect(CLARIFY, "1/2019", D(2019, 1, 1), "2"), Effect(CLARIFY, "2/2019", D(2019, 2, 1))
    assert not Ledger([base, other, note(on_base), new]).standing("note").in_force
    assert Ledger([base, other, note(on_base, on_other), new]).standing("note").in_force
    # not sure which order it explains, or it also makes a rule of its own: it stays, never dropped on a guess
    unsure = Effect(CLARIFY, "1/2019", D(2019, 1, 1), "2", agreed=False)
    assert Ledger([base, note(unsure), new]).standing("note").in_force
    assert Ledger([base, other, note(on_base, Effect(REPLACE, "2/2019", D(2019, 2, 1))), new]).standing("note").in_force


def test_two_orders_that_cite_each_other_do_not_loop():
    a = Order("a", "1/2019", D(2019, 1, 1), [Effect(CLARIFY, "2/2019", D(2019, 2, 1))])
    b = Order("b", "2/2019", D(2019, 2, 1), [Effect(CLARIFY, "1/2019", D(2019, 1, 1))])
    book = Ledger([a, b])
    assert book.standing("a").in_force and book.standing("b").in_force


def test_a_missing_order_in_between_is_noticed_only_after_its_date():
    # the 2023 order replaces both the 2018 one and one of 27.03.2020 that is not in the papers
    book = laptops()
    gap = lambda on: [k.effect.dated for k in book.standing("2018", on=on).perhaps_replaced_by_missing]
    assert gap(D(2021, 1, 1)) == [D(2020, 3, 27)] and gap(D(2019, 1, 1)) == []
    assert not book.standing("2023", on=D(2024, 1, 1)).perhaps_replaced_by_missing


def test_subject_lines_tell_neighbours_from_strangers():
    laptop = "Instructions for the purchase of laptops/notebooks and similar devices for eligible officers - revised guidelines"
    assert same_subject(laptop, "Instructions for the purchase of laptops notebooks and similar devices for eligible officers O.M. Dated 20th February, 2018")
    fifth = "Revision of rates of Dearness Allowance to the employees drawing pay as per 5th Central Pay Commission"
    assert not same_subject(fifth, fifth.replace("5th", "6th")) and same_subject(fifth, fifth.replace("5th", "Fifth"))
    assert not same_subject("", "") and not same_subject(laptop, fifth)


def test_an_order_taken_from_the_middle_of_a_chain_is_noticed():
    t = "Revision of rates of Dearness Allowance"
    a = Order("a", "1/4(i)/2025-E.II(B)", D(2025, 10, 6), starts=D(2025, 7, 1), title=t)
    c = Order("c", "1/2(i)/2026-E.II(B)", D(2026, 10, 29), [Effect(REPLACE, "1/1(i)/2026-E.II(B)", D(2026, 4, 22))], starts=D(2026, 7, 1), title=t)
    gap = lambda on: bool(Ledger([a, c]).standing("a", on=on).perhaps_replaced_by_missing)
    # the missing one was signed in April, but this series applies from months before the signature
    assert gap(D(2026, 5, 1)) and gap(D(2026, 3, 1)) and not gap(D(2025, 11, 1))
    c.title = "Purchase of laptops"
    assert not gap(D(2026, 5, 1))


def test_the_exact_words_overrule_a_wrong_action_and_impossible_links_are_left_out():
    import json
    from still_in_force.records import effects_from, possible
    say = lambda **k: json.dumps({"changes": [dict(action="amend", order_number="1(13)/97-E.II(B)", order_date="3rd October, 1997", paragraphs=["3"]) | k]})
    stays = effects_from(say(words="The provisions contained in paras 3, 4 and 5 shall continue to be applicable"), 1)
    assert [e.action for e in stays] == [UNCHANGED]
    assert effects_from(say(words="in supersession of the O.M., the rest shall continue to apply", action="replace"), 1)[0].action == REPLACE
    assert effects_from(say(words="with the concurrence of C&AG", all_earlier_orders=True), 1)[0].number != ALL
    assert effects_from(say(words="In supersession of all earlier orders on the subject", all_earlier_orders=True), 1)[0].number == ALL
    own = date(2020, 6, 23)
    links = [Effect(REPLACE, "even number", None, ""), Effect(REPLACE, "1/2", own, ""), Effect(REPLACE, "1/2", date(2014, 10, 8), ""), Effect(REPLACE, ALL, None, "")]
    assert possible(links, own) == links[2:]


def test_a_short_year_after_a_month_name():
    from still_in_force.records import read_date
    assert read_date("1st August, 06") == date(2006, 8, 1) and read_date("1st August, 2006") == date(2006, 8, 1)


def test_answers_in_every_form_are_read_the_same_way():
    from still_in_force.records import read_answer
    said = lambda r: tuple(read_answer(r)[k] for k in ("status", "answer", "source", "missing_date"))
    assert said("The limit is Rs 1,50,000 plus taxes. [doe_211:2]") == ("answered", "The limit is Rs 1,50,000 plus taxes.", "doe_211:2", "")
    assert said("I don\u2019t know.") == said("I don't know") == ("not_in_papers", "", "", "")
    assert said("MISSING ORDER, 13.07.2018") == ("chain_incomplete", "", "", "2018-07-13")
    assert said('{"source": "doe_211:2", "words": "four years", "answer": "4 years", "missing_order_date": ""}') == ("answered", "4 years", "doe_211:2", "")
    assert said('{"source": "", "words": "", "answer": "", "missing_order_date": "13.07.2018"}') == ("chain_incomplete", "", "", "2018-07-13")
    assert said('{"source": "", "words": "", "answer": "", "missing_order_date": ""}')[0] == "not_in_papers"
    assert said("No, the officer keeps it. [doe_211:2]")[:2] == ("answered", "No, the officer keeps it.")
    assert read_answer('{"status": "answered", "answer": "x"}') == {"status": "answered", "answer": "x"}


def test_a_refusal_is_a_refusal_even_with_a_yes_or_no_in_front():
    from still_in_force.records import read_answer
    for said in ("No, I don't know. [doe_040]", "No. I don\u2019t know.", "No, the pages do not contain the answer.", "Yes. The page does not mention this.",
                 "No, the rate is not stated on these pages, which only list older ones."):
        assert read_answer(said)["status"] == "not_in_papers", said
    for said in ("No, taxes are not included.", "No.", "Yes, 180 days.", "No, this page does not apply to State Governments."):
        assert read_answer(said)["status"] == "answered", said


def test_what_the_page_says_about_an_order_only_counts_when_the_words_govern_it():
    from still_in_force.records import check_words, merge_reads, printed_action
    d = date(2026, 4, 22)
    raised = "The undersigned is directed to refer to O.M. No. 1/1(iii)/2026-E.II(B) dated 22nd April, 2026 on the subject and to say that the rate {} w.e.f. 1st July, 2026."
    assert printed_action(d, raised.format("shall be enhanced from the existing rates of 483% to 497%")) == REPLACE
    assert printed_action(d, raised.format("shall be enhanced from 60% to 63%")) == REPLACE
    assert printed_action(d, raised.format("applies to all")) is None
    assert printed_action(d, "In supersession of O.M. No. 1/2 dated 1.1.2020 and O.M. No. 1/3 dated 22.04.2026, it is decided") == REPLACE
    assert printed_action(d, "In supersession of para 3 of O.M. No. 1/3 dated 22.04.2026, it is decided") is None
    assert printed_action(d, "In supersession of O.M. 1/2 dated 1.1.2020 and in continuation of O.M. No. 1/3 dated 22.04.2026") is None
    assert printed_action(d, "any allowance not mentioned in O.M. No. 1/3 dated 22.04.2026 shall continue; older ones stand superseded") is None
    assert printed_action(d, "O.M. No. 1/3 dated 22.04.2026 stands withdrawn.") == WITHDRAW
    page = raised.format("shall be enhanced from the existing rates of 483% to 497%")
    first = check_words([Effect(AMEND, "1/2(iii)/2026-E.II(B)", d, "1")], page)     # wrong action, wrong number, wrong paragraph
    link, = merge_reads(first, [])
    assert (link.action, link.number, link.para, link.agreed) == (REPLACE, "1/1(iii)/2026-E.II(B)", "", True)
