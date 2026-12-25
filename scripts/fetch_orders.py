"""Download the proposed public orders listed in data/orders_index.csv and record their SHA-256."""
import csv, hashlib, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUT = ROOT / "data" / "pdfs"
HOST = "doe.gov.in"


def fetch(job):
    i, row = job
    parts = urllib.parse.urlsplit(row["url"])
    if parts.hostname != HOST:
        return i, row, None, "other host"
    path = OUT / f"doe_{i:03d}.pdf"
    if not path.exists():
        url = parts._replace(path=urllib.parse.quote(urllib.parse.unquote(parts.path))).geturl()
        err = ""
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    if urllib.parse.urlsplit(r.url).hostname != HOST:
                        return i, row, None, "redirected away"
                    data = r.read(12_000_000)
                if not data.startswith(b"%PDF"):
                    return i, row, None, "not a PDF"
                path.write_bytes(data)
                break
            except Exception as e:
                err = str(e)[:80]
                time.sleep(1 + attempt)
        else:
            return i, row, None, err
    return i, row, hashlib.sha256(path.read_bytes()).hexdigest(), ""


rows = [r for r in csv.DictReader(open(ROOT / "data/orders_index.csv", encoding="utf8")) if r["proposed"]]
OUT.mkdir(exist_ok=True)
with ThreadPoolExecutor(4) as ex:
    done = list(ex.map(fetch, enumerate(rows)))
with open(ROOT / "data/orders_files.csv", "w", newline="", encoding="utf8") as f:
    w = csv.writer(f)
    w.writerow(["file", "subject", "number", "title", "listed_date", "sha256", "url"])
    for i, r, sha, err in done:
        if sha:
            w.writerow([f"doe_{i:03d}.pdf", r["subject"], r["number"], r["title"], r["date"], sha, r["url"]])
bad = [(i, r["title"][:50], e) for i, r, s, e in done if not s]
size = sum(p.stat().st_size for p in OUT.glob("*.pdf"))
print(len(done) - len(bad), "ok", round(size / 1e6, 1), "MB; unique", len({s for *_, s, _ in done if s}), "failed", bad)
sys.exit(bool(bad))
