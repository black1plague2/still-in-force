"""Lay chosen order pages side by side for reading. Usage: sheet.py out.png file[:page] ..."""
import sys
from pathlib import Path
import fitz
from PIL import Image
ROOT = Path(__file__).parents[1]
ims = []
for a in sys.argv[2:]:
    f, _, p = a.partition(":")
    page = fitz.open(ROOT / f"data/pdfs/doe_{int(f):03d}.pdf")[int(p or 1) - 1]
    s = 1000 / page.rect.height
    pm = page.get_pixmap(matrix=fitz.Matrix(s, s))
    ims.append(Image.frombytes("RGB", (pm.width, pm.height), pm.samples))
w = Image.new("RGB", (sum(i.width for i in ims) + 10 * len(ims), max(i.height for i in ims)), "red")
x = 0
for i in ims:
    w.paste(i, (x, 0)); x += i.width + 10
w.save(ROOT / "data/work" / sys.argv[1])
