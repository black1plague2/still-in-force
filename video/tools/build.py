"""Places every scene from the length of each spoken line, and writes data.js and the sound and film tags in index.html.
While a line has no recording yet, its length is worked out from its number of words, so the picture can be built first."""
import json
import re
import subprocess
import wave
from pathlib import Path

HERE = Path(__file__).parents[1]
A = HERE / "assets"
FPS = 30
lines = json.loads((HERE / "script.json").read_text(encoding="utf8"))["lines"]
lines = {k: v for k, v in lines.items() if v != "TO MEASURE"}
heard = json.loads((A / "vo/words.json").read_text(encoding="utf8")) if (A / "vo/words.json").exists() else {}


def seconds(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout)


def guess(text):
    out, t = [], 0.0
    for w in text.split():
        d = 0.16 + 0.045 * len(re.sub(r"\W", "", w))
        out.append({"text": w, "start": round(t, 3), "end": round(t + d, 3)})
        t += d + (0.34 if w[-1] in ".?" else 0.16 if w[-1] == "," else 0)
    return out


voice = {k: A / f"vo/{k}.wav" for k in lines if (A / f"vo/{k}.wav").exists() and k in heard}
words = {k: heard[k] if k in voice else guess(v) for k, v in lines.items()}
length = {k: seconds(voice[k]) if k in voice else words[k][-1]["end"] + 0.1 for k in lines}

# scene, its line, quiet before it, quiet after it
PLAN = [("hook", "s1", .45, .35), ("title", None, 0, 1.9), ("rare", "s2", .35, .35), ("reads", "s3", .4, .5), ("test", "s4", .4, .5), ("public", "s5", .35, .5),
        ("laptop", "s6", .4, .3), ("past", "s7", .2, .4), ("away", "s8", .35, .5), ("fails", "s9", .4, .5), ("table", "s10", .35, .5), ("end", "s11", .35, 1.9)]
t, scenes, vo = 0.0, {}, {}
for scene, line, before, after in PLAN:
    if line and line not in lines:
        continue
    start = t
    if line:
        t += before
        vo[line] = {"start": round(t, 3), "dur": round(length[line], 3)}
        t += length[line]
    t += after
    scenes[scene] = [round(start, 3), round(t, 3)]
TOTAL = round(t, 3)


def at(line, word, nth=1, edge="start"):
    """When a word is spoken, in seconds of the whole film."""
    if line not in vo:
        return 0
    hits = [w for w in words[line] if re.sub(r"\W", "", w["text"]).lower() == word.lower()]
    return round(vo[line]["start"] + hits[nth - 1][edge], 3)


cues = dict(
    h_ask=at("s1", "What") - .1, h_page=at("s1", "This") - .1, h_try=at("s1", "To") + .1, h_empty=at("s1", "empty"), h_pic=at("s1", "picture"),
    r_count=at("s2", "In"), r_six=at("s2", "six"),
    p_words=at("s3", "reads"), p_num=at("s3", "words") - .1, p_date=at("s3", "date") - .1, p_old=at("s3", "older") - .3,
    t_forty=at("s4", "forty"), t_pat=at("s4", "Patrams") - .1, t_24=at("s4", "twenty"), t_pdf=at("s4", "text") - .2, t_14=at("s4", "fourteen"), t_win=at("s4", "reader") - .2, t_21=at("s4", "twenty", 2),
    l_ask=at("s6", "What") - .1, l_ans=at("s6", "One"), l_par=at("s6", "here"),
    b_drag=at("s7", "back") - .2, b_stop=at("s7", "stops"), b_miss=at("s7", "missing"), b_page=at("s7", "later"), b_names=at("s7", "names"),
    a_ten=at("s8", "one") - .2, a_five=at("s8", "five") - .3, a_twice=at("s8", "Twice") - .1, a_none=at("s8", "seven") - .4, a_zero=at("s8", "none"),
    f_ask=at("s9", "Do") - .1, f_yes=at("s9", "yes"), f_no=at("s9", "no"), f_later=at("s9", "later"), f_all=at("s9", "all"), f_doubt=at("s9", "doubt"), f_shows=at("s9", "shows"),
    w_tie=at("s10", "tied"), w_25=at("s10", "twenty"), w_newest=at("s10", "newest"), w_same=at("s10", "changed"),
    e_script=at("s11", "one") - .2, e_name=at("s11", "Still") - .25)
if "s5" in vo:
    cues |= dict(v_1=at("s5", "Patram") - .1, v_89=at("s5", "eighty"), v_2=at("s5", "Windows") - .3, v_50=at("s5", "fifty", 2), v_3=at("s5", "text") - .3, v_43=at("s5", "forty"))
cues = {k: round(v, 3) for k, v in cues.items()}

# music: thirty second pieces joined, quieter under the voice; its loudness drives the stamp and the lamp
bed, env, beats = A / "music/bed.wav", [], []
pieces = sorted((A / "music").glob("piece*.wav")) if (A / "music").exists() else []
if pieces:
    order = [pieces[i % len(pieces)] for i in range(int(TOTAL // 28) + 1)]
    chain, last = "", "[0:a]"
    for i in range(1, len(order)):
        chain += f"{last}[{i}:a]acrossfade=d=1.8:c1=tri:c2=tri[x{i}];"
        last = f"[x{i}]"
    chain += f"{last}atrim=0:{TOTAL + .2},afade=t=in:d=0.6,afade=t=out:st={TOTAL - 2.6}:d=2.6,loudnorm=I=-20:TP=-2:LRA=11[m]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *sum([["-i", str(p)] for p in order], []), "-filter_complex", chain, "-map", "[m]", "-ar", "48000", "-ac", "2", str(bed)], check=True)
    import numpy as np
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(bed), "-af", "lowpass=f=180,highpass=f=35", "-ac", "1", "-ar", "12000", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
    hop = 12000 // FPS
    e = np.sqrt(np.mean(x[:len(x) // hop * hop].reshape(-1, hop) ** 2, axis=1))
    e = np.clip(e / (np.percentile(e, 98) + 1e-9), 0, 1)
    env = [round(float(v), 3) for v in e]
    rise = np.maximum(0, np.diff(e, prepend=e[0]))
    for i in range(1, len(rise) - 1):
        if rise[i] > np.percentile(rise, 88) and rise[i] >= max(rise[i - 1], rise[i + 1]) and (not beats or i / FPS - beats[-1] >= .3):
            beats.append(round(i / FPS, 3))

S, E = (lambda k: scenes[k][0]), (lambda k: scenes[k][1])
tags = [f'<audio id="vo-{k}" src="assets/vo/{k}.wav" data-start="{vo[k]["start"]}" data-duration="{vo[k]["dur"]}" data-track-index="20" data-volume="1"></audio>' for k in voice]
if pieces:
    lane = [{"t": 0, "v": 1}]
    for v in vo.values():
        a, b = v["start"], v["start"] + v["dur"]
        if len(lane) > 1 and a - lane[-2]["t"] < 1.2:
            lane = lane[:-2] + [{"t": round(b, 3), "v": .26}, {"t": round(b + .45, 3), "v": 1}]
        else:
            lane += [{"t": round(max(.01, a - .3), 3), "v": 1}, {"t": round(a, 3), "v": .26}, {"t": round(b, 3), "v": .26}, {"t": round(b + .45, 3), "v": 1}]
    auto = json.dumps({"version": 1, "lanes": [{"target": "volume", "points": lane}]}).replace('"', "&quot;")
    tags.append(f'<audio id="music" src="assets/music/bed.wav" data-start="0" data-duration="{TOTAL}" data-track-index="21" data-volume="0.9" data-automation="{auto}"></audio>')
sounds = [(.5, "typing", .35), (cues["h_page"], "whoosh", .5), (cues["h_try"], "click-soft", .5), (cues["h_empty"], "error", .3), (S("title") - .25, "whoosh-cinematic", .5), (S("title") + .42, "impact-bass-1", .8),
          (S("rare") - .3, "whoosh", .5), (cues["r_count"], "typing", .3), (cues["r_six"] + .5, "pop", .5), (S("reads") - .3, "whoosh-short", .55), (cues["p_num"], "click", .45), (cues["p_date"], "click", .45), (cues["p_old"], "click", .45),
          (S("test") - .3, "whoosh", .5), (cues["t_24"], "pop", .5), (cues["t_14"], "pop", .45), (cues["t_21"], "pop", .45), (S("laptop") - .3, "whoosh-cinematic", .5), (cues["l_ask"], "key-press", .4), (cues["l_ans"] - .05, "impact-bass-2", .45),
          (cues["b_drag"], "whoosh-short", .4), (cues["b_stop"], "impact-bass-1", .65), (cues["b_names"], "ping", .3), (S("away") - .3, "whoosh", .5), (cues["a_five"], "impact-bass-2", .45), (cues["a_twice"], "error", .3), (cues["a_zero"], "click", .4),
          (S("fails") - .3, "whoosh-cinematic", .45), (cues["f_no"], "error", .35), (cues["f_all"], "click-soft", .5), (S("table") - .3, "whoosh", .5), (cues["w_25"], "click", .4), (cues["w_newest"], "click", .4), (S("end") - .3, "whoosh-short", .5),
          (cues["e_script"], "typing", .35), (cues["e_name"] + .12, "impact-bass-1", .75), (cues["e_name"] + .2, "chime", .3)]
if "public" in scenes:
    sounds.append((S("public") - .3, "whoosh-short", .5))
for i, (when, name, loud) in enumerate(sounds):
    d = seconds(A / f"sfx/{name}.mp3")
    tags.append(f'<audio id="fx{i}" src="assets/sfx/{name}.mp3" data-start="{round(max(0, when), 3)}" data-duration="{round(min(d, 3.0, TOTAL - when), 3)}" data-track-index="{30 + i}" data-volume="{loud}"></audio>')

# film: each pair says which moment of the recording belongs to which moment of the voice
marks = {n: json.loads((A / f"footage/{n}.json").read_text()) for n in ("laptop", "past", "ticket")}
film = {
    "laptop": [(S("laptop") - .3, .2), (cues["l_ask"], .9), (cues["l_ans"] - .35, marks["laptop"]["asked"]), (cues["l_ans"] + 1.6, marks["laptop"]["asked"] + 1.9), (S("past") + .3, 8.2)],
    "past": [(S("past") - .3, .1), (cues["b_drag"], marks["past"]["drag"]), (cues["b_stop"] - .1, marks["past"]["stopped"]), (cues["b_page"] - .5, marks["past"]["scrolled"] - 1.5), (cues["b_page"] + .8, marks["past"]["scrolled"] + .1), (E("past") + .3, marks["past"]["scrolled"] + 2.6)],
    "ticket": [(S("fails") - .3, .1), (cues["f_ask"], .6), (cues["f_yes"] - .9, marks["ticket"]["asked"]), (cues["f_yes"] + 1.0, marks["ticket"]["asked"] + 1.9), (cues["f_later"] - .5, marks["ticket"]["shown"] + .9), (cues["f_later"] + .9, marks["ticket"]["scrolled"]), (E("fails") + .3, marks["ticket"]["scrolled"] + 2.3)],
}
html = (HERE / "index.html").read_text(encoding="utf8")
for n, (name, pts) in enumerate(film.items()):
    out = []
    for i, ((a, m), (b, k)) in enumerate(zip(pts, pts[1:])):
        out.append(f'<video id="v-{name}-{i}" src="assets/footage/{name}.mp4" data-start="{a:.3f}" data-duration="{b - a:.3f}" data-media-start="{m:.3f}" data-playback-rate="{min(4, max(.1, (k - m) / (b - a))):.3f}" data-track-index="{5 + n}" muted playsinline></video>')
    html = re.sub(rf"<!--{name}-->.*?<!--/{name}-->", lambda _: f"<!--{name}-->" + "\n".join(out) + f"<!--/{name}-->", html, flags=re.S)
html = re.sub(r"<!--sound-->.*?<!--/sound-->", lambda _: "<!--sound-->" + "\n".join(tags) + "<!--/sound-->", html, flags=re.S)
html = re.sub(r'(id="root"[^>]*data-duration=")[0-9.]+', rf"\g<1>{TOTAL}", html)
(HERE / "index.html").write_text(html, encoding="utf8", newline="\n")
caps = [{"w": w["text"], "s": round(vo[k]["start"] + w["start"], 3), "e": round(vo[k]["start"] + w["end"], 3), "l": k} for k in vo for w in words[k]]
report = (HERE.parent / "data/work/report_now.txt")
start = report.read_text(encoding="utf8").split("holdout questions\n")[1].splitlines()[:7] if report.exists() else []
data = dict(fps=FPS, total=TOTAL, scenes=scenes, cues=cues, words=caps, env=env, beats=beats, term=[s[:62].rstrip() for s in start],
            read=[r["reply"] for r in map(json.loads, (HERE.parent / "runs/patram_replies.jsonl").open(encoding="utf8")) if r["label"] == "text doe_150:1"][:1])
(HERE / "data.js").write_text("window.D = " + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf8")
print("total", TOTAL, "voice", len(voice), "of", len(lines), scenes)
