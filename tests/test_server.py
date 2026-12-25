"""The GPU side with a stand in launch script and a stand in server. No GPU, no Docker, no Patram."""
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "gpu"))
import server as gpu  # noqa: E402
from spent import cost  # noqa: E402

LAUNCH = """#!/usr/bin/env bash
set -euo pipefail
GPU=$1; PORT=$2; MODEL=$3
docker rm -f patram15 >/dev/null 2>&1 || true
docker run -d --name patram15 --gpus "\\"device=${GPU}\\"" --ipc=host --shm-size 16g -p ${PORT}:8000 \\
  -v "${MODEL}:/model:ro" -v "${MODEL}/vllm_patch/patched.py:/site/patched.py:ro" \\
  -e HF_HUB_OFFLINE=1 --env NAME="two words" vllm/vllm-openai:v0.30.0 \\
  --model /model --served-model-name patram --limit-mm-per-prompt '{"image": 4}' --port PORTNO
until curl -sf http://localhost:${PORT}/health; do sleep 5; done
"""
SERVER = '''
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def say(self, body):
        self.send_response(200); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self.say(b"ok")
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.say(json.dumps({"choices": [{"message": {"content": "stand in words"}, "finish_reason": "stop"}]}).encode())
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
'''


def model_folder(tmp_path, port="8000"):
    m = tmp_path / "model"
    (m / "vllm_patch").mkdir(parents=True)
    (m / "vllm_patch/launch_vllm.sh").write_text(LAUNCH.replace("PORTNO", port), encoding="utf8", newline="\n")
    (m / "vllm_patch/patched.py").write_text("patched = True\n")
    return m


def test_reads_what_the_launch_script_asks_docker_for(tmp_path):
    m = model_folder(tmp_path)
    plan = gpu.ask_launch_script(m, wait=20)
    assert plan.image == "vllm/vllm-openai:v0.30.0"
    assert plan.command == ["vllm", "serve", "--model", "/model", "--served-model-name", "patram",
                            "--limit-mm-per-prompt", '{"image": 4}', "--port", "8000"]
    assert [d for _, d in plan.mounts] == ["/model", "/site/patched.py"]
    assert plan.env == {"HF_HUB_OFFLINE": "1", "NAME": "two words"}


TWO_STEPS = """#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd -W 2>/dev/null || pwd)
WORK="OUTSIDE/made"; mkdir -p "$WORK"; NAME="patram-${USER}"
docker run --rm --mount "type=bind,src=$HERE/patched.py,dst=OUTSIDE/in/patched.py" --entrypoint bash img:1 -c "
set -e
cp 'OUTSIDE/in/patched.py' 'OUTSIDE/made/registry.py'
echo registered >> 'OUTSIDE/made/registry.py'"
docker run -d --name "$NAME" -v "$WORK/registry.py:/site/registry.py:ro" --entrypoint bash img:1 -c "
exec vllm serve /model --port 8000"
"""


def test_the_first_docker_step_is_really_done_and_the_second_is_the_server(tmp_path, monkeypatch):
    """BharatGen's script first prepares two files in a short container, then starts the server."""
    monkeypatch.delenv("USER", raising=False)
    m = model_folder(tmp_path)
    (m / "vllm_patch/launch_vllm.sh").write_text(TWO_STEPS.replace("OUTSIDE", tmp_path.as_posix()), encoding="utf8", newline="\n")
    plan = gpu.ask_launch_script(m, wait=30)
    assert (tmp_path / "made/registry.py").read_text().replace("\r", "") == "patched = True\nregistered\n"
    assert plan.command == ["bash", "-c", "\nexec vllm serve /model --port 8000"] and plan.mounts[0][1] == "/site/registry.py"
    assert gpu.port_of(plan.command) == 8000


def test_a_first_step_that_fails_stops_everything(tmp_path):
    m = model_folder(tmp_path)
    (m / "vllm_patch/launch_vllm.sh").write_text(TWO_STEPS.replace("OUTSIDE", tmp_path.as_posix()).replace("set -e\n", "echo anchor not found; exit 1\n"), encoding="utf8", newline="\n")
    with pytest.raises(SystemExit, match="anchor not found"):
        gpu.ask_launch_script(m, wait=30)


def test_the_model_arrives_whole(tmp_path):
    src = tmp_path / "bucket"
    (src / "deep").mkdir(parents=True)
    (src / "deep/a.bin").write_bytes(bytes(range(256)) * 41)
    (src / "empty").write_bytes(b"")
    gpu.bring(src, tmp_path / "here", at_once=4, block=1000)
    assert (tmp_path / "here/deep/a.bin").read_bytes() == bytes(range(256)) * 41 and (tmp_path / "here/empty").exists()


def test_a_launch_script_that_fails_says_why(tmp_path):
    m = model_folder(tmp_path)
    (m / "vllm_patch/launch_vllm.sh").write_text("echo no gpu found; exit 3\n", newline="\n")
    with pytest.raises(SystemExit, match="no gpu found"):
        gpu.ask_launch_script(m, wait=20)


def test_other_ways_to_write_the_same_docker_line():
    p = gpu.read_docker_run(["--rm", "--gpus=all", "--mount", "type=bind,src=/a,dst=/b", "--entrypoint", "python3", "img", "x.py", "--port=9"])
    assert (p.mounts, p.command, gpu.port_of(p.command)) == ([("/a", "/b")], ["python3", "x.py", "--port=9"], 9)


def test_a_patched_file_takes_the_place_of_the_installed_one(tmp_path):
    m, site = model_folder(tmp_path), tmp_path / "site/patched.py"
    site.parent.mkdir()
    site.write_text("old")
    gpu.put_in_place([(str(m / "vllm_patch/patched.py"), str(site))])
    assert site.read_text() == "patched = True\n"
    with pytest.raises(SystemExit, match="not here"):
        gpu.put_in_place([(str(m / "gone"), str(site))])


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_whole_run_with_a_stand_in_server(tmp_path, monkeypatch):
    """Start, wait, run a command that asks the server, save its files, stop the server."""
    port, work, store = free_port(), tmp_path / "work", tmp_path / "store"
    work.mkdir(); store.mkdir()
    (store / "old_1.txt").write_text("read last time")
    stand_in = tmp_path / "server_stand_in.py"
    stand_in.write_text(SERVER)
    monkeypatch.setattr(gpu, "ask_launch_script", lambda m: gpu.Plan("img", [sys.executable, str(stand_in), str(port), "--port", str(port)]))
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(gpu.subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1])
    for k, v in dict(WORK=work, STORE=store, IMAGE="img", MODEL=tmp_path).items():
        monkeypatch.setenv(k, str(v))
    job = (f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r})\n"
           "from pathlib import Path; from still_in_force.model import Patram\n"
           "assert Path('runs/old_1.txt').exists()\n"
           "print(Patram(Path('runs/patram_replies.jsonl')).ask('read', b'png'))")
    assert gpu.main(["--", sys.executable, "-c", job]) == 0
    saved = json.loads((store / "patram_replies.jsonl").read_text(encoding="utf8"))
    assert saved["reply"] == "stand in words"
    assert started[0].poll() is not None


def test_a_wrong_image_is_refused_before_anything_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu, "ask_launch_script", lambda m: gpu.Plan("vllm/vllm-openai:v0.31.0", ["x"]))
    monkeypatch.setenv("IMAGE", "vllm/vllm-openai:v0.30.0")
    with pytest.raises(SystemExit, match="v0.31.0"):
        gpu.main([])


def test_a_torn_last_line_is_read_again_not_fatal(tmp_path):
    sys.path.insert(0, str(ROOT / "src"))
    from still_in_force.model import Patram
    f = tmp_path / "r.jsonl"
    f.write_text('{"key": "a", "reply": "ok"}\n{"key": "b", "rep', encoding="utf8")
    assert Patram(f, url="").replies == {"a": "ok"}


def test_the_hourly_rate_is_the_price_of_the_machine_that_is_asked_for():
    import re
    text = (ROOT / "gpu/patram.sh").read_text(encoding="utf8")
    cpu, memory = map(int, re.search(r"--cpu (\d+) --memory (\d+)Gi", text).groups())
    assert float(re.search(r"^RATE=([\d.]+)", text, re.M)[1]) == round(3600 * (0.00036522 + cpu * 0.000018 + memory * 0.000002), 2)


def test_cost_counts_finished_and_running_jobs():
    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    runs = [{"status": {"startTime": "2026-12-24T09:00:00.5Z", "completionTime": "2026-12-24T10:00:00.5Z"}},
            {"status": {"startTime": "2026-12-24T11:30:00Z"}}, {"status": {}}]
    assert cost(runs, 2.0, now) == 3.0


GCLOUD = """#!/usr/bin/env bash
echo "$*" >> "$ASKED"
case "$*" in
  *"objects describe"*) exit $NO_WEIGHTS ;;
  *"executions list"*) echo "$RUNS" ;;
  *"jobs list"*) echo patram; exit ${LIST_FAILS:-0} ;;
esac
"""


@pytest.mark.parametrize("no_weights,runs,code,word,gpu_started", [
    (1, "[]", 1, "No GPU was started", False),
    (0, "[]", 0, "adds at most 3.19", True),
    (0, json.dumps([{"status": {"startTime": "2026-12-01T00:00:00Z", "completionTime": "2026-12-01T05:00:00Z"}}]), 1, "could pass the cap", False),
    (0, json.dumps([{"status": {"startTime": "2099-12-01T00:00:00Z"}}]), 1, "no second one was started", False),
    (0, "not json", 1, "Could not read what has been spent", False),
])
def test_the_runner_never_starts_a_gpu_without_weights_or_past_the_cap(tmp_path, no_weights, runs, code, word, gpu_started):
    if gpu_started and not (ROOT / "data/pdfs/doe_215.pdf").exists():
        pytest.skip("needs the orders: python scripts/fetch_orders.py")
    import os
    fake = tmp_path / "gcloud"
    fake.write_text(GCLOUD, encoding="utf8", newline="\n")
    fake.chmod(0o755)
    asked = tmp_path / "asked"
    env = os.environ | dict(PATH=str(tmp_path) + os.pathsep + os.environ["PATH"], ASKED=asked.as_posix(), NO_WEIGHTS=str(no_weights), RUNS=runs, PROJECT="a-project", BUCKET="a-bucket")
    r = subprocess.run([shutil.which("bash"), "gpu/patram.sh", "job", "first"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == code, r.stdout + r.stderr
    assert word in r.stdout + r.stderr
    if gpu_started:     # a comma splits arguments unless another separator is named, and the order list has commas
        assert "--args=^@^-c@mkdir -p /work" in asked.read_text(encoding="utf8")
    assert ("jobs execute patram" in asked.read_text(encoding="utf8")) is gpu_started


def test_the_card_watch_stops_a_run_without_a_card_but_forgives_a_short_gap(capsys):
    import threading
    import card
    ended = []
    says = iter([(True, "one card")] + [(False, "none")] * 3 + [(True, "one card")] + [(False, "none")] * 4)
    card.watch(lambda: ended.append(1), threading.Event(), every=0, ask=lambda: next(says))
    out = capsys.readouterr().out
    assert ended == [1] and next(says, None) is None and out.count("NOT USABLE") == 2 and out.count("ok,") == 2


def test_no_driver_means_no_card(monkeypatch):
    import card
    monkeypatch.setattr(card.ctypes, "CDLL", lambda name: (_ for _ in ()).throw(OSError("no such library")))
    good, said = card.look()
    assert not good and "cuda missing" in said and "driver missing" in said
