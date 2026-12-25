"""Turns docs/WRITE_UP.md into docs/WRITE_UP.pdf with the browser on this computer, and says how many pages it has."""
import html
import re
import subprocess
from pathlib import Path

import fitz

DOCS = Path(__file__).parents[1] / "docs"
BROWSERS = ("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/google-chrome", "/usr/bin/chromium")
STYLE = """@page { size: A4; margin: 13mm 15mm 12mm } body { font: 9.6pt/1.34 "Segoe UI", Arial, sans-serif; color: #171b2e; margin: 0 }
h1 { font-size: 16pt; margin: 0 0 4pt } h2 { font-size: 10.6pt; margin: 7pt 0 2pt; color: #1d3a96 } p { margin: 0 0 4pt } ul { margin: 0 0 4pt; padding-left: 13pt } li { margin: 0 0 1.6pt }
table { break-inside: avoid; border-collapse: collapse; margin: 3pt 0 5pt; font-size: 9pt } th, td { border-bottom: .5pt solid #a9b4a4; padding: 1.2pt 10pt 1.2pt 0; text-align: left } th { font-weight: 600 }
code { font: 8.4pt Consolas, monospace } a { color: #1d3a96; text-decoration: none }"""


def inline(s: str) -> str:
    s = html.escape(s, quote=False)
    for mark, tag in ((r"\*\*(.+?)\*\*", "b"), (r"`(.+?)`", "code")):
        s = re.sub(mark, rf"<{tag}>\1</{tag}>", s)
    return re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', s)


def page(text: str) -> str:
    out = []
    for block in re.split(r"\n\s*\n|\n(?=[-#|] )|(?<=\n)(?=\|)", text.strip()):
        for line in filter(None, block.split("\n")):
            if m := re.match(r"(#+) (.*)", line):
                out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
            elif line.startswith("- "):
                out.append(f"<li>{inline(line[2:])}</li>")
            elif line.startswith("|"):
                if not set(line) <= set("|- "):
                    tag = "td" if out and out[-1].startswith("<tr>") else "th"
                    out.append("<tr>" + "".join(f"<{tag}>{inline(c.strip())}</{tag}>" for c in line.strip("|").split("|")) + "</tr>")
            else:
                out.append(f"<p>{inline(line)}</p>")
    body = re.sub(r"((?:<li>.*</li>\n?)+)", r"<ul>\1</ul>", "\n".join(out))
    return f"<!doctype html><meta charset=utf8><title>Still in Force</title><style>{STYLE}</style>" + re.sub(r"((?:<tr>.*</tr>\n?)+)", r"<table>\1</table>", body)


if __name__ == "__main__":
    source, target = DOCS / "WRITE_UP.html", DOCS / "WRITE_UP.pdf"
    source.write_text(page((DOCS / "WRITE_UP.md").read_text(encoding="utf8")), encoding="utf8")
    browser = next(b for b in BROWSERS if Path(b).exists())
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={target}", source.as_uri()], check=True, capture_output=True)
    source.unlink()
    with fitz.open(target) as f:
        print(f"{len(f)} pages")
        if len(f) > 2:
            print("too long; the last page starts with:", f[2].get_text()[:300])
        for i, p in enumerate(f, 1):
            p.get_pixmap(dpi=80).save(DOCS.parent / f"data/work/write_up_{i}.png")
