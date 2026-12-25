import json
import sys
import zipfile
from pathlib import Path

import fitz

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
import public


def example(i, name, answer="195 to 205 Centigrade", page=1):
    return dict(uid=f"u{i}", query=f"steam temperature number {i}", reference_answer=answer,
                meta_info=dict(file_name=name, reference_page=[page], source_type="Text", query_type="Single-Hop"))


def test_same_questions_every_time_and_whole_documents():
    ex = [example(i, f"f{i % 40}.pdf") for i in range(400)]
    a, b = public.choose(ex), public.choose(list(reversed(ex)))
    assert a == b and len(a[1]) == 150 and len(a[0]) == 15


def test_marking():
    q = dict(chain="pub_001", pages=["pub_001:10", "pub_001:11"], answer="195-205 Centigrade")
    good = public.mark(q, dict(status="answered", answer="195-205 centigrade", source="[pub_001:11]", pages=["pub_001:11", "pub_002:1"]))
    assert good["found"] and good["cited"] and good["right"] and not good["refused"]
    bad = public.mark(q, dict(status="answered", answer="Rs 40", source="pub_002:1", pages=["pub_002:1"]))
    assert not (bad["found"] or bad["cited"] or bad["right"])
    whole = dict(q, answer="The steam temperature should be between 195 and 205 Centigrade during extraction")
    assert public.mark(whole, dict(status="answered", answer="195 and 205 Centigrade", source="", pages=[]))["right"]
    assert not public.mark(whole, dict(status="answered", answer="300 Centigrade", source="", pages=[]))["right"]
    assert public.mark(q, dict(status="not_in_papers", answer="195-205 centigrade", pages=[]))["refused"]


def test_prepare_read_and_report_with_a_stand_in(tmp_path, monkeypatch):
    folder, data = tmp_path / "down", tmp_path / "data"
    folder.mkdir()
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "steam temperature 195 to 205 Centigrade")
    with zipfile.ZipFile(folder / "vidoseek_pdf_document.zip", "w") as z:
        z.writestr("docs/a.pdf", pdf.tobytes())
        z.writestr("__MACOSX/docs/a.pdf", b"junk")
    (folder / "vidoseek.json").write_text(json.dumps({"examples": [example(1, "a.pdf"), example(2, "a.pdf")]}))
    monkeypatch.setattr(public, "DATA", data)
    public.prepare(folder)
    chosen = json.loads((data / "chosen.json").read_text(encoding="utf8"))

    class StandIn:
        def ask(self, prompt, image=None, max_tokens=0, label=""):
            return "steam temperature 195 to 205 Centigrade" if image else '{"status":"answered","answer":"195 to 205 Centigrade","source":"pub_001:1"}'
    run = public.Run(tmp_path / "runs_root", StandIn(), ["pub_001"], workers=1, pdfs=data / "pdfs", topic=chosen["names"])
    (data / "way.json").write_text(json.dumps({"way": "short"}))
    text = public.report(run, chosen["questions"])
    assert text.count("100.0%") == 6, text


def test_the_trial_uses_other_documents():
    cut = public.split([example(i, f"f{i % 40}.pdf") for i in range(400)])
    assert len(cut["questions"]) == 150 and len(cut["trial"]) == 30
    assert not set(cut["names"]) & set(cut["trial_names"]) and not {q["id"] for q in cut["questions"]} & {q["id"] for q in cut["trial"]}
