"""Which pages of the downloaded orders hold real text, hidden OCR text over a scan, or only a picture?"""
import csv, json, re
from collections import Counter, defaultdict
from pathlib import Path
import fitz

ROOT = Path(__file__).parents[1]
fitz.TOOLS.mupdf_display_errors(False)
meta = {r["file"]: r for r in csv.DictReader(open(ROOT / "data/orders_files.csv", encoding="utf8"))}
seen, pages, texts = {}, [], {}
for name, m in meta.items():
    if m["sha256"] in seen:
        continue
    seen[m["sha256"]] = name
    doc = fitz.open(ROOT / "data/pdfs" / name)
    for i, p in enumerate(doc):
        t = p.get_text()
        area = abs(p.rect.width * p.rect.height) or 1
        img = max((abs(fitz.Rect(x["bbox"]).width * fitz.Rect(x["bbox"]).height) / area for x in p.get_image_info()), default=0)
        words = re.findall(r"[A-Za-z]{2,}", t)
        n = len(re.sub(r"\s", "", t))
        kind = ("scan, no text" if n < 40 else "scan, hidden OCR text" if img > 0.6 else "born digital")
        # legacy Hindi fonts and broken encodings give text without ordinary English words
        common = sum(w.lower() in {"the", "of", "to", "and", "in", "is", "for", "on"} for w in words)
        garbled = kind != "scan, no text" and common < 0.05 * max(len(words), 1)
        pages.append(dict(file=name, page=i + 1, kind=kind, garbled=garbled, chars=n, year=(m["listed_date"] or "")[-4:], subject=m["subject"]))
    texts[name] = [p.get_text() for p in doc]
json.dump(texts, open(ROOT / "data/work/pdf_text.json", "w", encoding="utf8"), ensure_ascii=False)
json.dump(pages, open(ROOT / "data/work/pages.json", "w", encoding="utf8"))
print(len(texts), "unique files", len(pages), "pages")
print("pages", Counter(p["kind"] for p in pages), "garbled/non English", Counter(p["kind"] for p in pages if p["garbled"]))
byfile = defaultdict(list)
for p in pages: byfile[p["file"]].append(p)
first = Counter((("20" + v[0]["year"][2:]) if False else ("2015+" if v[0]["year"] >= "2015" else "before 2015"), v[0]["kind"]) for v in byfile.values())
print("first page kind by age", dict(first))
print("files with at least one page without text", sum(any(p["kind"] == "scan, no text" for p in v) for v in byfile.values()))
print("page counts", sorted(Counter(len(v) for v in byfile.values()).items()))
