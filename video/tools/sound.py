"""Voice, word times and music for the film, made on Google Cloud for under 1 USD. Existing files are kept, so nothing is paid for twice.
Usage: python video/tools/sound.py voice [line ...] | words [line ...] | music     (needs GOOGLE_CLOUD_PROJECT and the gcloud sign in)"""
import base64
import difflib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parents[1]
VO, RAW, MUSIC = HERE / "assets/vo", HERE / "assets/vo_raw", HERE / "assets/music"
SPEC = json.loads((HERE / "script.json").read_text(encoding="utf8"))
PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
SAY = {"BharatGen": "भारत Gen", "Patram": "पत्रम्"}       # said the Indian way; the captions keep the English spelling
NOT = "vocals, singing, choir, harsh distortion, loud drums"
PIECES = {"piece1": ("Quiet, curious instrumental for a short film about old paper files. Soft felt piano, light plucked strings, gentle steady pulse at 96 bpm, warm low bass, minor key turning hopeful", 11),
          "piece2": ("Quiet, confident instrumental for a short film about old paper files. Felt piano, light plucked strings, soft shaker, gentle steady pulse at 96 bpm, warm low bass, hopeful", 12),
          "piece3": ("Quiet, thoughtful instrumental for a short film about old paper files. Felt piano, low cello notes, light plucked strings, gentle steady pulse at 96 bpm, honest and calm", 13)}


def call(url, body):
    token = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Authorization": f"Bearer {token}", "x-goog-user-project": PROJECT, "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=300).read())
    except urllib.error.HTTPError as e:
        sys.exit(f"{e.code} {e.read().decode()[:600]}")


def voice(key):
    out = RAW / f"{key}.wav"
    if not out.exists():
        text = SPEC["lines"][key]
        for name, sound in SAY.items():
            text = text.replace(name, sound)
        r = call("https://texttospeech.googleapis.com/v1/text:synthesize", {"input": {"text": text, "prompt": SPEC["prompt"]}, "voice": {"languageCode": "en-US", "name": "Achernar", "modelName": "gemini-2.5-pro-tts"},
                  "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}})
        out.write_bytes(base64.b64decode(r["audioContent"]))
    # no quiet at the ends, none longer than about a third of a second inside, one loudness for all lines
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.04:stop_periods=-1:stop_threshold=-36dB:stop_duration=0.32:stop_silence=0.32,"
                    "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse,loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "1", str(VO / f"{key}.wav")], check=True)


def words(key, done):
    r = call("https://speech.googleapis.com/v1/speech:recognize", {"config": {"encoding": "LINEAR16", "sampleRateHertz": 48000, "languageCode": "en-US", "enableWordTimeOffsets": True, "model": "latest_long",
             "speechContexts": [{"phrases": SPEC["lines"][key].split()}]}, "audio": {"content": base64.b64encode((VO / f"{key}.wav").read_bytes()).decode()}})
    heard = [(w["word"], float(w["startTime"][:-1]), float(w["endTime"][:-1])) for x in r.get("results", []) for w in x["alternatives"][0].get("words", [])]
    said, norm = SPEC["lines"][key].split(), lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
    times = [None] * len(said)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [norm(w) for w in said], [norm(w[0]) for w in heard], autojunk=False).get_opcodes():
        if tag == "equal":
            times[i1:i2] = [w[1:] for w in heard[j1:j2]]
        elif tag == "replace":      # numbers come back as digits: share their time by the length of the words
            a, b, size = heard[j1][1], heard[j2 - 1][2], [len(w) + 2 for w in said[i1:i2]]
            for k in range(i2 - i1):
                times[i1 + k] = (a + (b - a) * sum(size[:k]) / sum(size), a + (b - a) * sum(size[:k + 1]) / sum(size))
    for i, t in enumerate(times):
        if t is None:
            a = times[i - 1][1] if i else 0.0
            times[i] = (a, next((u[0] for u in times[i + 1:] if u and u[0] > a), a + .3))
    done[key] = [{"text": w, "start": round(a, 3), "end": round(max(b, a + .08), 3)} for w, (a, b) in zip(said, times)]
    print(key, "| heard:", " ".join(w[0] for w in heard))


if __name__ == "__main__":
    step, only = sys.argv[1], sys.argv[2:]
    for d in (VO, RAW, MUSIC):
        d.mkdir(parents=True, exist_ok=True)
    if step == "music":
        for name, (prompt, seed) in PIECES.items():
            if not (MUSIC / f"{name}.wav").exists():
                r = call(f"https://us-central1-aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/us-central1/publishers/google/models/lyria-002:predict", {"instances": [{"prompt": prompt, "negative_prompt": NOT, "seed": seed}], "parameters": {}})
                p = r["predictions"][0]
                (MUSIC / f"{name}.wav").write_bytes(base64.b64decode(p.get("bytesBase64Encoded") or p["audioContent"]))
                print(name, flush=True)
    else:
        path = VO / "words.json"
        done = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        for key in only or SPEC["lines"]:
            voice(key) if step == "voice" else words(key, done)
            if step == "words":
                path.write_text(json.dumps(done, indent=1), encoding="utf8")
            else:
                print(key, flush=True)
