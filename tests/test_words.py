"""Text that judges read: plain words, and no number that no run has given."""
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PUBLIC = [ROOT / p for p in ("README.md", "docs/WRITE_UP.md", "app/static/index.html", "app/static/app.js", "app/server.py", "app/stand_in.json")]


def test_no_banned_words():
    for f in PUBLIC:
        text = f.read_text(encoding="utf8")
        assert not re.search(r"\b(demo|mvp|mock|placeholder text)\b", text, re.I), f
        assert "\u2014" not in text and "\u2013" not in text, f


def test_results_stay_blank_until_there_is_a_results_file():
    if (ROOT / "docs/RESULTS.md").exists():
        return
    for f in ("README.md", "docs/WRITE_UP.md"):
        text = (ROOT / f).read_text(encoding="utf8")
        rows = [l for l in text.splitlines() if re.match(r"\| \**(PDF text|Windows|Plain search|Newest|Many pages|Ledger)", l)]
        assert len(rows) == 6 and all(l.count("TO MEASURE") == 4 for l in rows)
