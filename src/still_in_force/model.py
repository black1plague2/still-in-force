"""One door to Patram. Every reply is saved, so results can be printed again without a GPU."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable


class NotSaved(RuntimeError):
    pass


def short(prompt: str) -> str:
    """A name for one wording of a question, so a reply to an older wording is never taken for a reply to this one."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:6]


class Patram:
    def __init__(self, saved: Path, url: str | None = None, token: str | None = None):
        self.saved = Path(saved)
        self.url = url if url is not None else os.environ.get("PATRAM_URL", "")
        self.token = token if token is not None else os.environ.get("PATRAM_TOKEN", "")
        self.token_command = os.environ.get("PATRAM_TOKEN_CMD", "")     # prints a fresh token; Google's last one hour
        self.pauses = (3, 15)       # seconds before the second and third try
        self.replies, self.said, self.cut, self.lock = {}, {}, set(), threading.Lock()
        if self.saved.exists():
            for line in self.saved.read_text(encoding="utf8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:    # a run that was stopped in the middle of a line; that page is read again
                    continue
                self.replies[r["key"]] = r["reply"]
                self.said[r.get("label"), r.get("asked")] = r["reply"]
                if r.get("cut_off"):
                    self.cut.add(r["label"])

    def ask(self, prompt: str, image: bytes | list[bytes] | Callable | None = None, max_tokens: int = 700, label: str = "") -> str:
        """Greedy decoding, so the same page and prompt give the same reply."""
        # Without a server only saved replies count. A label and wording name one question about one set of pages, so no picture is drawn.
        if not self.url and (label, short(prompt)) in self.said:
            return self.said[label, short(prompt)]
        if callable(image):
            image = image()
        images = image if isinstance(image, list) else [image] if image else []
        key = hashlib.sha256(b"patram-1.5|%d|" % max_tokens + prompt.encode() + b"|" + b"|".join(images)).hexdigest()[:24]
        if key in self.replies:
            return self.replies[key]
        if not self.url:
            raise NotSaved(f"no saved reply for {label or key}; set PATRAM_URL to run the model")
        content = [{"type": "text", "text": prompt}]
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(i).decode()}} for i in images] + content
        body = {"model": "patram", "temperature": 0, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]}
        choice = self.send(json.dumps(body).encode())
        reply, cut = choice["message"]["content"] or "", choice.get("finish_reason") == "length"
        self.replies[key] = reply
        if cut:
            self.cut.add(label)
        self.saved.parent.mkdir(parents=True, exist_ok=True)
        with self.lock, open(self.saved, "a", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(dict(key=key, label=label, asked=short(prompt), cut_off=cut, reply=reply) | ({"error": choice["error"]} if "error" in choice else {}), ensure_ascii=False) + "\n")
        return reply

    def headers(self) -> dict:
        return {"Authorization": "Bearer " + self.token} if self.token else {}

    def send(self, body: bytes) -> dict:
        """One bad page must not stop a paid run: a refused request is saved as an empty reply, a lost one is tried again."""
        renewed, pauses = False, list(self.pauses)
        while True:
            req = urllib.request.Request(self.url.rstrip("/") + "/v1/chat/completions", body, {"Content-Type": "application/json"} | self.headers())
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return json.load(r)["choices"][0]
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and self.token_command and not renewed:
                    self.token, renewed = subprocess.run(self.token_command, shell=True, capture_output=True, text=True, timeout=60).stdout.strip(), True
                    continue
                if e.code in (400, 413, 422):       # too long, or a picture it cannot open
                    return {"message": {"content": ""}, "error": e.read().decode("utf8", "replace")[:300]}
                if e.code < 500 and e.code != 429 or not pauses:
                    raise
            except OSError:
                if not pauses:
                    raise
            time.sleep(pauses.pop(0))
