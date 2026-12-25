"""A pretend Patram for walking through the "add your own orders" path without a GPU. It knows two invented orders only.

  python scripts/stand_in_reader.py       makes data/work/rehearsal/*.pdf and answers on http://127.0.0.1:8766
  PATRAM_URL=http://127.0.0.1:8766 python app/server.py

Never used for results. Any page it does not know gets an empty reply.
"""
import base64
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import fitz

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
from run import draw

ORDERS = {
    "canteen_2020.pdf": dict(number="C/1/2020", date="01.02.2020", changes=[], price="Rs 50", lines=[
        "No. C/1/2020", "Office canteen (an invented office)", "Dated 1 February 2020", "", "Subject: Price of a full meal", "",
        "1. The price of a full meal at the canteen shall be Rs 50.", "", "2. The canteen is open from 9 am to 5 pm."]),
    "canteen_2024.pdf": dict(number="C/7/2024", date="01.02.2024", price="Rs 90", changes=[
        dict(action="amend", order_number="C/1/2020", order_date="01.02.2020", paragraphs=["1"], all_earlier_orders=False)], lines=[
        "No. C/7/2024", "Office canteen (an invented office)", "Dated 1 February 2024", "", "Subject: Price of a full meal", "",
        "1. In partial modification of para 1 of order No. C/1/2020 dated 1 February 2020,",
        "the price of a full meal at the canteen shall be Rs 90.", "", "2. All other terms stay the same."]),
}


def make(folder: Path) -> dict[bytes, dict]:
    folder.mkdir(parents=True, exist_ok=True)
    known = {}
    for name, order in ORDERS.items():
        pdf = fitz.open()
        page = pdf.new_page()
        for i, line in enumerate(order["lines"]):
            page.insert_text((72, 90 + 24 * i), line, fontsize=12)
        (folder / name).write_bytes(pdf.tobytes())
        known[draw(str(folder / name), 1, 150)] = order
    return known


def reply(prompt: str, order: dict | None) -> str:
    if prompt.startswith("Transcribe"):
        return "\n".join(order["lines"]) if order else "[unreadable]"
    if prompt.startswith("Look at"):
        return json.dumps({"number": order["number"], "date": order["date"]} if order else {})
    if '"first_words"' in prompt:
        i = next(i for i, l in enumerate(order["lines"]) if "price of a full meal at" in l) if order else 0
        return json.dumps({"first_words": " ".join(order["lines"][i].split()[1:8]), "top": 90 + 24 * i, "bottom": 130 + 24 * i} if order else {})
    if '"changes"' in prompt:
        return json.dumps({"changes": order["changes"] if order else []})
    # The answer step: the newest label that still stands and talks about the meal.
    labels = re.findall(r"\[(own_\d+:\d+)\] order (\S+) dated (\S+)", prompt)
    asked = prompt.split("Question", 1)[-1].lower()
    if not labels or not re.search(r"meal|price|canteen", asked):
        return '{"status": "not_in_papers", "answer": ""}'
    label, number, _ = max(labels, key=lambda x: x[2])
    price = next((o["price"] for o in ORDERS.values() if o["number"] == number), "")
    return json.dumps({"status": "answered", "answer": price, "source": label})


class Door(BaseHTTPRequestHandler):
    known: dict = {}

    def log_message(self, *a):
        pass

    def say(self, body: bytes):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.say(b"ok")

    def do_POST(self):
        parts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"][0]["content"]
        picture = next((base64.b64decode(p["image_url"]["url"].split(",")[1]) for p in parts if p["type"] == "image_url"), None)
        time.sleep(0.6)
        self.say(json.dumps({"choices": [{"message": {"content": reply(parts[-1]["text"], self.known.get(picture))}, "finish_reason": "stop"}]}).encode())


if __name__ == "__main__":
    Door.known = make(ROOT / "data/work/rehearsal")
    print("pretend reader on http://127.0.0.1:8766, orders in data/work/rehearsal", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8766), Door).serve_forever()
