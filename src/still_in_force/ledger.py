"""Work out which paragraph of which order governs, from what each order says it changes.

The records come from Patram. Nothing in this file calls a model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher

from .search import words

REPLACE, AMEND, CLARIFY, EXTEND, WITHDRAW, UNCHANGED = (
    "replace", "amend", "clarify", "extend", "withdraw", "unchanged")
ENDS = {REPLACE, WITHDRAW}
LEANS = {AMEND, CLARIFY}   # an order that only does these has no life without the order it speaks about; a continuation can stand alone

LINKED, NUMBER_DIFFERS, AMBIGUOUS, MISSING, BLANKET = (
    "linked", "number differs", "ambiguous", "missing", "all earlier")
ALL = "ALL"  # "in supersession of all earlier instructions on the subject"


def norm_number(s: str) -> str:
    """'F.No. 08(64)/2016-E-II-A' and '8(64)/2016-E.II(A)' are the same file number."""
    s = re.sub(r"^\s*(?:O\.?\s?M\.?\s*)?(?:F\s*\.?\s*)?(?:Nos?\b\s*\.?\s*)?(?:F\s*\.\s*)?", "", s.strip(), flags=re.I)
    parts = re.findall(r"\d+|[A-Z]+", re.sub(r"(?<=[A-Z])[^A-Z0-9]+(?=[A-Z])", "", s.upper()))
    return " ".join(str(int(p)) if p.isdigit() else p for p in parts)


def alike(a: str, b: str) -> bool:
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def only_year_or_letters_differ(a: str, b: str) -> bool:
    """'8 64 2017 EIIA' and '8 64 2016 EIIA'. A different file or serial number, (i) or (ii), is a different order."""
    core = lambda s: [p for p in s.split() if re.fullmatch(r"\d+|[IVX]+", p) and not re.fullmatch(r"(?:19|20)\d\d", p)]
    return core(a) == core(b) and alike(a, b)


DULL = set("regarding reg regard grant order instruction dated central government govt employee effective revised revision guideline "
           "implementation recommendation relating".split())
PAY = {"fifth": "5", "sixth": "6", "seventh": "7"}


def subject(title: str) -> tuple[frozenset, frozenset]:
    """The words that say what an order is about, and which Pay Commission it is for."""
    t = re.sub(r"note\s*book", "notebook", re.sub(r"lap\W?top", "laptop", title.lower()))
    pay = re.findall(r"(\d+|fifth|sixth|seventh)\s*(?:st|nd|rd|th)?\s+(?:central\s+)?(?:pay\b|cpc)", t)
    dull = lambda w: w in DULL or len(w) < 3 or not w.isalpha() or re.match("jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec", w)
    return frozenset(PAY.get(p, p) for p in pay), frozenset(w for w in words(t) if not dull(w))


def same_subject(a: str, b: str) -> bool:
    (pay_a, a_words), (pay_b, b_words) = subject(a), subject(b)
    return pay_a == pay_b and len(a_words & b_words) >= 0.5 * len(a_words | b_words) > 0


@dataclass
class Effect:
    action: str
    number: str = ""            # as printed; "even number" means the citing order's own number
    dated: date | None = None
    para: str = ""              # empty means the whole order
    page: int = 1
    agreed: bool = True         # did both reads of this line give the same number and date?
    words: str = ""             # the words on the page that make the change, as copied by the model
    checked: bool = False       # the page, read separately, says this about that order in plain words


@dataclass
class Order:
    id: str
    number: str
    dated: date
    effects: list[Effect] = field(default_factory=list)
    starts: date | None = None
    topic: str = ""             # subject group; a blanket replacement only reaches orders in the same one
    title: str = ""             # its subject line
    bundle_from: int = 0        # first page that starts another order inside the same file, 0 if there is none

    @property
    def in_effect_from(self) -> date:
        return self.starts or self.dated


@dataclass
class Link:
    source: str
    effect: Effect
    state: str
    target: str | None = None
    candidates: tuple[str, ...] = ()

    @property
    def verified(self) -> bool:
        return self.state == LINKED and self.effect.agreed

    @property
    def counts(self) -> bool:
        """Sure enough to end an order: one known target, and both reads said the same. The rest only warns."""
        return self.state in (LINKED, NUMBER_DIFFERS) and self.effect.agreed


def cited_number(order: Order, effect: Effect) -> str:
    """An order that cites "even number" means its own file number."""
    return order.number if not effect.number or re.search(r"even\s+n(?:o|umber)", effect.number, re.I) else effect.number


def resolve(order: Order, effect: Effect, orders: list[Order]) -> Link:
    """Find the cited order. What it prints, number and date, must fit; anything less is flagged, never hidden."""
    if effect.number == ALL:
        older = tuple(o.id for o in orders if o.topic and o.topic == order.topic and o.dated < order.dated)
        return Link(order.id, effect, BLANKET, None, older)
    want = norm_number(cited_number(order, effect))
    others = [o for o in orders if o.id != order.id]
    same_number = [o for o in others if norm_number(o.number) == want]
    if effect.dated:
        exact = [o for o in same_number if o.dated == effect.dated]
        if len(exact) == 1:
            return Link(order.id, effect, LINKED, exact[0].id)
        if exact:
            return Link(order.id, effect, AMBIGUOUS, None, tuple(o.id for o in exact))
        # Orders do cite each other with the wrong year in the number, so a unique match like that on the same date counts, flagged.
        near = [o for o in others if o.dated == effect.dated and only_year_or_letters_differ(norm_number(o.number), want)]
        if len(near) == 1:
            return Link(order.id, effect, NUMBER_DIFFERS, near[0].id)
        # A misread serial number would look like a missing order, so an order of that day on the same subject is named as a doubt.
        near = near or [o for o in others if o.dated == effect.dated and alike(norm_number(o.number), want)
                        and (not o.title or not order.title or same_subject(o.title, order.title))]
        if near:
            return Link(order.id, effect, AMBIGUOUS, None, tuple(o.id for o in near))
        return Link(order.id, effect, MISSING)
    if len(same_number) == 1:
        return Link(order.id, effect, NUMBER_DIFFERS if not effect.number else LINKED, same_number[0].id)
    if same_number:
        return Link(order.id, effect, AMBIGUOUS, None, tuple(o.id for o in same_number))
    return Link(order.id, effect, MISSING)


def para_key(p: str) -> tuple[str, ...]:
    """'Para 2 (iv)' -> ('2', 'IV'), so that para 2 covers para 2(iv)."""
    p = re.sub(r"\b(?:sub|paras?|paragraphs?|clause|no)\b", " ", p, flags=re.I)
    return tuple(re.findall(r"\d+|[A-Z]+", p.upper()))


def covers(target: str, para: str) -> bool:
    t, p = para_key(target), para_key(para)
    return p[:len(t)] == t


@dataclass
class Standing:
    in_force: bool
    changed_by: list[Link] = field(default_factory=list)   # changes to exactly this text, oldest first
    see_also: list[Link] = field(default_factory=list)     # clarifies, extends, or changes only part of it
    maybe_replaced_by: list[Link] = field(default_factory=list)
    ended_with: list[Link] = field(default_factory=list)   # it only spoke about these orders, and they have been replaced
    perhaps_replaced_by_missing: list[Link] = field(default_factory=list)   # orders between this one and the next that we do not have
    warnings: list[str] = field(default_factory=list)


class Ledger:
    def __init__(self, orders: list[Order]):
        ids = [o.id for o in orders]
        if len(set(ids)) != len(ids):
            raise ValueError("two orders share one id")
        self.orders = {o.id: o for o in orders}
        self.links = [resolve(o, e, orders) for o in orders for e in o.effects]

    def standing(self, order_id: str, para: str = "", on: date | None = None) -> Standing:
        """Where one paragraph of one order stands on a given day."""
        on = on or date.max
        order = self.orders[order_id]
        out = Standing(in_force=order.in_effect_from <= on)
        if not out.in_force:
            out.warnings.append("this order had not started yet")
        def when(link):
            src = self.orders[link.source]
            return (src.in_effect_from, src.dated, src.id)

        for link in sorted(self.links, key=when):
            src, e = self.orders[link.source], link.effect
            if src.in_effect_from > on or e.action == UNCHANGED:
                continue
            if link.target != order_id:
                if order_id in link.candidates and link.state == BLANKET:
                    out.maybe_replaced_by.append(link)
                    out.warnings.append(f"{link.source} says it replaces all earlier orders on its subject, without naming this one")
                elif order_id in link.candidates:
                    if e.action in ENDS and covers(e.para, para):
                        out.maybe_replaced_by.append(link)
                    out.warnings.append(f"{link.source} may change this order; the citation fits more than one")
                continue
            if src.dated < order.dated:
                out.warnings.append(f"{link.source} is older than the order it claims to change; ignored")
                continue
            if not link.verified:
                out.warnings.append(f"link from {link.source} is not verified ({link.state})")
            hits_all = covers(e.para, para)
            if e.action in ENDS and hits_all and not link.counts:
                out.maybe_replaced_by.append(link)      # a doubt never ends an order
            elif e.action in ENDS and hits_all:
                out.in_force = False
                out.changed_by.append(link)
            elif e.action == AMEND and e.para and hits_all:
                out.changed_by.append(link)
            elif hits_all or covers(para, e.para):
                out.see_also.append(link)
        for k in out.changed_by:
            back = [w for w in self.links if w.target == k.source and w.effect.action == WITHDRAW and not w.effect.para
                    and w.counts and self.orders[w.source].in_effect_from <= on]
            if back and k.effect.action in ENDS:
                out.warnings.append(f"{k.source}, which replaced this order, was itself withdrawn by {back[0].source}; check if this one came back")
        if out.in_force:
            out.perhaps_replaced_by_missing = self._gap(order, on)
            out.warnings += [f"an order of {k.effect.dated} that is not in these papers may have replaced this one by then"
                             for k in out.perhaps_replaced_by_missing]
        if out.in_force and (ended := self._ended_with(order, on)):
            out.in_force, out.ended_with = False, ended
        return out

    def _gap(self, order: Order, on: date) -> list[Link]:
        """A later order replaces one that is not in the papers and is newer than this one. If that later order also replaces
        this one, or has the same subject line, the missing one probably came in between. Some series, like allowance rates,
        apply from months before the order is signed; if its neighbours do that, the missing one may have too."""
        back = lambda o: max(o.dated - o.in_effect_from, timedelta())
        reach = lambda k: k.effect.dated - max(back(order), back(self.orders[k.source]))
        found = [k for k in self.links if k.state == MISSING and k.effect.action == REPLACE and not k.effect.para and k.source != order.id
                 and k.effect.dated and order.dated < k.effect.dated and reach(k) <= on]
        enders = {k.source for k in self.links if k.target == order.id and k.effect.action == REPLACE and not k.effect.para}
        return [k for k in found if k.source in enders or same_subject(order.title, self.orders[k.source].title)]

    def _ended_with(self, order: Order, on: date) -> list[Link]:
        """An explanation of a replaced order goes with it. One doubt about any link keeps the order standing."""
        links = [k for k in self.links if k.source == order.id and k.effect.action != UNCHANGED]
        if not links or any(k.effect.action not in LEANS or not k.target or not k.effect.agreed for k in links):
            return []
        if any(self.orders[k.target].dated >= order.dated for k in links):   # a misread, and it would loop
            return []
        return links if all(not self.standing(k.target, k.effect.para, on).in_force for k in links) else []

    def missing(self) -> list[Link]:
        """Orders that are cited but are not among the papers."""
        return [k for k in self.links if k.state == MISSING]
