"""Everything we ask Patram. Prompts are fixed before the holdout run."""
import re
from datetime import date


READ_PAGE = ("Transcribe this page to Markdown. Keep the reading order, every number, date, file number and paragraph "
             "number exactly as printed. Write tables as Markdown tables. Include handwritten dates. "
             "Leave out signatures, stamps and page furniture. If a word cannot be read write [unreadable].")

HEADER = """Look at this government order. Give only this JSON:
{"number": "file number exactly as printed", "date": "date printed on the order, day first", "effective_from": "start date if the order states one, else empty", "subject": "subject line", "applies_to": "who it covers, in a few words"}"""

_FORM = """Give only this JSON, one entry for each older order that is changed:
{"changes": [{"words": "the words on the page that make the change, copied exactly, at most 25 words", "action": "replace|amend|clarify|extend|withdraw|unchanged", "order_number": "number of the older order exactly as printed, or 'even number'", "order_date": "date of the older order", "paragraphs": ["paragraph numbers of the older order that are touched, empty if none is named"], "all_earlier_orders": false}]}
replace: the older order ends or gives way to this one. "in supersession of", "stands superseded", or a new rate, limit or list takes the place of the one in the older order: "refer to O.M. ... and to say that the rate shall be enhanced from the existing".
amend: only a part of the older order changes. "in partial modification", "may be read as", "is substituted", "is done away with".
clarify: "it is clarified". extend: "in continuation of", "is also extended to". withdraw: "is withdrawn".
unchanged: the older order goes on as before. "shall continue to be applicable", "remain the same", "other conditions remain unchanged".
paragraphs are the numbers inside the older order, as this page names them. Never the paragraph numbers of this order itself.
If the page lists several older orders that it replaces, give every one of them.
Leave out orders that are only mentioned, laws, and rule books.
all_earlier_orders is true only where the page says so without naming them, for example "all earlier orders on the subject".
If it changes no older order give {"changes": []}."""

# Two wordings of one question, asked of the same picture. Where both replies say the same, the link is trusted.
# This pair was the best of those tried in eval/try_links.py.
_FIRST_FORM = """Give only this JSON:
{"changes": [{"action": "replace|amend|clarify|extend|withdraw|unchanged", "order_number": "number of the older order exactly as printed, or 'even number'", "order_date": "date of the older order", "paragraphs": ["paragraph numbers of the older order that are touched, empty if the whole order"], "all_earlier_orders": false}]}
replace: "in supersession of". amend: "in partial modification", "may be read as", "is substituted", "is done away with". clarify: "it is clarified". extend: "in continuation of", "also". withdraw: "withdrawn". unchanged: the order only says the rest stays the same.
Set all_earlier_orders to true only if it replaces all earlier instructions without naming them.
If it changes no older order give {"changes": []}."""

CHANGES_A = "Which older orders does this government order change, and how? Ignore orders that are mentioned only as background.\n" + _FIRST_FORM
CHANGES_B = "Which older orders does this government order change, and how?\n" + _FORM

PLACE = """Question: {question}
Answer: {answer}
Find the paragraph on this page that gives this answer. Give only this JSON:
{{"first_words": "the first eight words of that paragraph exactly as printed", "top": 0, "bottom": 0}}
top and bottom say where the paragraph starts and ends, from 0 at the top of the page to 1000 at the bottom. If the paragraph is not on this page give {{}}."""

_ANSWER = """Question (as things stood on {day}): {question}

Use only the pages above. Give only this JSON:
{{"status": "answered|not_in_papers|chain_incomplete", "answer": "short answer, starting with Yes or No for a yes or no question", "source": "the page label, for example doe_001:2", "missing_date": "only for chain_incomplete: date of the order that is needed"}}
not_in_papers: the pages do not deal with this question.
chain_incomplete: the pages show that another order sets the answer, and that order is not here."""

_WORDS = """Question (as things stood on {day}): {question}

Find the answer in the pages above. Give only this JSON:
{{"source": "label of the page that answers it", "words": "the words on that page that answer it, copied exactly", "answer": "short answer, starting with Yes or No for a yes or no question", "missing_order_date": ""}}
If no page answers it, leave source, words and answer empty.
If the pages show that another order sets the answer and that order is not here, leave answer empty and give the date of that order in missing_order_date."""

_PLAIN = """Question (as things stood on {day}): {question}

Answer from the pages above in one short sentence. Start with Yes or No for a yes or no question. End with the label of the page you used, in square brackets.
If the pages do not contain the answer, say only: I don't know.
If the pages show that another order sets the answer and that order is not here, say only: MISSING ORDER, and the date of that order."""

# One page at a time, as a reader would leaf through a file. "I don't know" is the answer Patram was trained to give when a page has none.
# Whether the page still counted on the day asked about is not for one page to know: the day is left out, and code picks the order.
_PAGE = """{about}Question: {question}
Say what this page sets, in one short sentence.{yes_no} Do not ask whether it is still in force; that is checked elsewhere. If it changes an amount, give only the new one. If nothing on this page answers the question, say only: I don't know."""

_PAGE_WORDS = """{about}Question: {question}
Find the sentence or the table row on this page that applies. Then reply in two lines:
Words: that sentence or row, copied exactly, at most 40 words
Answer: what it sets, in one short sentence.{yes_no}
Do not ask whether it is still in force; that is checked elsewhere. If it changes an amount, give only the new one. If nothing on this page answers the question, say only: I don't know."""

_CHOOSE = """Question (as things stood on {day}): {question}

Pages of different orders were read one at a time. Each line is what one page answered:
{lines}

{rules}Which line answers the question best? Reply with its letter only."""

FORMS = {"status": _ANSWER, "words": _WORDS, "plain": _PLAIN}

_PUBLIC = """Question: {question}

Use only the pages above. Give only this JSON:
{{"status": "answered|not_in_papers", "answer": "the answer in a few words", "source": "the page label, for example pub_001:2"}}
not_in_papers: the pages do not deal with this question."""

RULES = {
    "plain": "",
    "newest": "The pages are sorted with the newest order first. If two orders disagree, the newest one is right.\n\n",
    "ledger": ("Each page label says whether that order still stands on the day asked about, and what changed it. Do not answer from an "
               "order marked REPLACED or NOT YET STARTED. MAY BE REPLACED means nobody is sure. A change to one paragraph leaves the other paragraphs as they were.\n\n"),
}


def is_yes_no(question: str) -> bool:
    last = re.split(r"(?<=[.])\s+(?=[A-Z])", question.strip())[-1]
    last = re.sub(r"^(?:On|In|As on|Today)\b[^,]*,\s*", "", last)
    return bool(re.match(r"(?:is|are|was|were|can|could|do|does|did|must|may|might|should|shall|has|have|had|will|would)\b", last, re.I))


def without_day(question: str, as_of: str) -> str:
    """'On 1 March 2026, what was the rate?' becomes 'What was the rate?'. Only the day asked about goes; other dates stay."""
    if as_of:
        d = date.fromisoformat(as_of)
        question = re.sub(rf"\s*\b(?:as\s+)?on\s+{d.day}\s+{d:%B}\s+{d.year}\b,?", "", question, flags=re.I)
    question = re.sub(r",?\s*\btoday\b", "", question, flags=re.I).strip()
    if as_of:       # a page speaks in the present: "What was the rate" is "What is the rate" to it
        now = {"was": "is", "were": "are", "did": "does", "could": "can"}
        question = re.sub(r"\b(was|were|did|could)\b", lambda m: now[m[0].lower()], question, count=1, flags=re.I)
    return question[:1].upper() + question[1:]


def page_prompt(question: str, title: str, text: str | None, words: bool = False) -> str:
    """text: the page as words; None when the picture of the page goes with the question."""
    about = f"A page of the order: {title}\n" if title else ""
    return (f"{text}\n\n" if text is not None else "") + (_PAGE_WORDS if words else _PAGE).format(about=about, question=question, yes_no=" Start with Yes or No." if is_yes_no(question) else "")


def choose_prompt(method: str, question: str, day: str, lines: str) -> str:
    return _CHOOSE.format(day=day, question=question, lines=lines, rules={"newest": RULES["newest"].split(". ", 1)[1].strip() + "\n", "ledger": RULES["ledger"].strip() + "\n"}.get(method, ""))


def answer_prompt(method: str, question: str, day: str, pages: str, form: str = "status") -> str:
    form = _PUBLIC if method == "public" else FORMS[form]
    return pages + "\n\n" + RULES.get(method, "") + form.format(day=day, question=question)
