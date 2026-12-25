"""Start Patram 1.5 inside one GPU container, exactly as BharatGen's own launch script does.

  python server.py                     serve until stopped
  python server.py -- python run.py    serve, run one command against the server, save its files, stop
  python server.py --dry               do everything up to the start of the server, then stop. Needs no GPU

The official script (vllm_patch/launch_vllm.sh) starts a Docker container. We are already in a container, so a
stand in `docker` takes its place. The script calls docker twice: first a short run that prepares two vLLM files, which
we really do here, then the server, which we write down and start ourselves: same files in the same places, same
settings, same arguments. If BharatGen changes the script, this follows it.

  MODEL   folder with the model files, read only
  FROM    the model's folder in the private bucket mounted at /bucket, to bring it from first; empty if it is in MODEL
  BUCKET  the name of that bucket
  WORK    where the command runs; WORK/runs is copied to STORE every minute and at the end
  STORE   a mounted private bucket folder, empty to skip saving
  CARD    set to 1 to watch the graphics card and stop early if it goes away
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import card

ALONE = {"-d", "--detach", "--rm", "-i", "-t", "-it", "-ti", "-dit", "-itd", "--init", "--privileged", "-P", "--publish-all", "--read-only"}
STAND_IN = """#!/usr/bin/env bash
if [ "$1" = container ]; then shift; fi
if [ "$1" = run ]; then shift
  kept=no; for a in "$@"; do case "$a" in -d|--detach|-dit|-itd) kept=yes ;; esac; done
  if [ $kept = no ]; then exec "$PATRAM_PYTHON" "$PATRAM_STARTER" --step "$@"; fi
  printf '%s\\0' "$@" > "$DOCKER_ASKED.part"; mv "$DOCKER_ASKED.part" "$DOCKER_ASKED"; echo stand-in
fi
exit 0
"""


@dataclass
class Plan:
    image: str = ""
    command: list[str] = field(default_factory=list)
    mounts: list[tuple[str, str]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    folder: str = ""


def read_docker_run(args: list[str]) -> Plan:
    plan, entry, i = Plan(), [], 0
    while i < len(args) and args[i].startswith("-"):
        name, eq, value = args[i].partition("=")
        i += 1
        if name in ALONE and not eq:
            continue
        if not eq:
            value, i = args[i], i + 1
        if name in ("-v", "--volume"):
            if value.endswith((":ro", ":rw")):
                value = value[:-3]
            src, _, dst = value.rpartition(":")
            plan.mounts.append((src, dst))
        elif name == "--mount":
            part = dict(p.split("=", 1) for p in value.split(",") if "=" in p)
            plan.mounts.append((part.get("source") or part["src"], part.get("target") or part.get("dst") or part["destination"]))
        elif name in ("-e", "--env"):
            key, has, val = value.partition("=")
            plan.env[key] = val if has else os.environ.get(key, "")
        elif name in ("-w", "--workdir"):
            plan.folder = value
        elif name == "--entrypoint":
            entry = [value]
    if i >= len(args):
        raise SystemExit("The launch script ran docker without an image. Read vllm_patch/launch_vllm.sh by hand.")
    plan.image = args[i]
    plan.command = (entry or ["vllm", "serve"]) + args[i + 1:]
    return plan


def ask_launch_script(model: Path, wait: float = 60) -> Plan:
    """Run the official script with the stand in docker and keep what it asked for."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:   # the script may leave a sleeping child behind
        fake, asked = Path(tmp) / "docker", Path(tmp) / "asked"
        fake.write_text(STAND_IN, encoding="utf8", newline="\n")
        fake.chmod(0o755)
        env = os.environ | {"PATH": tmp + os.pathsep + os.environ["PATH"], "DOCKER_ASKED": asked.as_posix(),
                            "PATRAM_PYTHON": Path(sys.executable).as_posix(), "PATRAM_STARTER": Path(__file__).resolve().as_posix(),
                            "USER": os.environ.get("USER") or "patram"}      # the script needs USER; this container has none
        with open(Path(tmp) / "log", "w+", encoding="utf8", errors="replace") as log:
            script = subprocess.Popen([shutil.which("bash") or "bash", (model / "vllm_patch/launch_vllm.sh").as_posix(), "0", "8000", model.as_posix()],
                                      env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
            end = time.time() + wait
            while time.time() < end and not asked.exists() and script.poll() is None:
                time.sleep(0.1)
            found = asked.exists()
            if script.poll() is None:       # the script may go on to wait for a server that is not there
                script.terminate()
            script.wait()
            log.seek(0)
            said = log.read()[-2000:]
        if not found:
            raise SystemExit(f"The launch script never started docker. It said:\n{said}")
        return read_docker_run(asked.read_text(encoding="utf8").rstrip("\0").split("\0"))


def put_in_place(mounts) -> None:
    for src, dst in mounts:
        src, dst = Path(src), Path(dst)
        if not src.exists():
            raise SystemExit(f"The launch script wants {src}, which is not here")
        if src.resolve() == dst.resolve():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_file():
            shutil.copyfile(src, dst)
        elif dst.exists() and any(dst.iterdir()):
            raise SystemExit(f"{dst} already has files in it; not hiding them")
        else:
            if dst.exists():
                dst.rmdir()
            dst.symlink_to(src, target_is_directory=True)


def do_step(args: list[str]) -> int:
    """A docker run the script waits for: done here, with its files in the places it asked for."""
    plan = read_docker_run(args)
    put_in_place(plan.mounts)
    return subprocess.run([shutil.which(plan.command[0]) or plan.command[0], *plan.command[1:]], env=os.environ | plan.env, cwd=plan.folder or None).returncode


def from_bucket(bucket: str):
    """Read a piece straight from Google's storage. Through the mounted folder the same files took over four minutes."""
    ask = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(ask, timeout=20) as r:
        key = json.load(r)["access_token"]

    def read(f: Path, a: int, want: int) -> bytes:
        name = urllib.parse.quote(f.relative_to("/bucket").as_posix(), safe="")
        r = urllib.request.Request(f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{name}?alt=media",
                                   headers={"Authorization": f"Bearer {key}", "Range": f"bytes={a}-{a + want - 1}"})
        with urllib.request.urlopen(r, timeout=120) as got:
            return got.read()
    return read


def from_folder(f: Path, a: int, want: int) -> bytes:
    with open(f, "rb") as i:
        i.seek(a)
        return i.read(want)


def bring(src: Path, dst: Path, read=from_folder, at_once: int = 32, block: int = 32 * 1024 * 1024) -> float:
    """Copy the model from the mounted bucket, many pieces at once. One stream alone is several times slower."""
    start, jobs = time.time(), []
    for f in [p for p in src.rglob("*") if p.is_file()]:
        to, size = dst / f.relative_to(src), f.stat().st_size
        to.parent.mkdir(parents=True, exist_ok=True)
        with open(to, "wb") as out:
            out.truncate(size)
        jobs += [(f, to, a, min(block, size - a)) for a in range(0, size, block)]

    def piece(job):
        f, to, a, want = job
        for n in range(4):
            try:
                data = read(f, a, want)
                if len(data) == want:
                    break
            except OSError as e:
                print("piece asked for again:", f.name, e, flush=True)
            time.sleep(n)
        else:
            raise OSError(f"{f.name}: a piece did not come back whole")
        with open(to, "r+b") as o:
            o.seek(a)
            o.write(data)
    with ThreadPoolExecutor(at_once) as pool:
        list(pool.map(piece, jobs))
    return time.time() - start


def port_of(command: list[str]) -> int:
    for i, a in enumerate(command):
        if a == "--port":
            return int(command[i + 1])
        if a.startswith("--port="):
            return int(a[7:])
    return 8000


def wait_until_ready(url: str, server, limit: float = 1500, step: float = 3) -> float:
    start = time.time()
    while time.time() - start < limit:
        if server.poll() is not None:
            raise SystemExit(f"Patram stopped while starting, exit code {server.returncode}")
        try:
            with urllib.request.urlopen(url + "/health", timeout=5) as r:
                if r.status == 200:
                    return time.time() - start
        except OSError:
            pass
        time.sleep(step)
    raise SystemExit(f"Patram was not ready after {limit:.0f} seconds")


def copy_new(src: Path, dst: Path) -> int:
    """Copy files that are new or have changed size. A half copied file never takes the place of a good one.
    Folders are left out: they only hold the replies again, one file for each page."""
    n = 0
    for f in [p for p in Path(src).glob("*") if p.is_file()]:
        to = Path(dst) / f.relative_to(src)
        if to.exists() and to.stat().st_size == f.stat().st_size:
            continue
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_name(to.name + ".part")
        shutil.copyfile(f, part)
        part.replace(to)
        n += 1
    return n


def run_with(server, url: str, command: list[str], work: Path, store: Path | None, every: float = 60) -> int:
    runs, stop = work / "runs", threading.Event()
    if store and store.exists():
        print("saved replies brought back:", copy_new(store, runs), flush=True)

    def keep_saving():
        while not stop.wait(every):
            try:
                copy_new(runs, store)
            except OSError as e:            # a file being written right now; the next round takes it
                print("save will be tried again:", e, flush=True)
    saver = threading.Thread(target=keep_saving, daemon=True)
    if store:
        saver.start()
    try:
        return subprocess.run(command, cwd=work, env=os.environ | {"PATRAM_URL": url}).returncode
    finally:
        stop.set()
        if store:
            saver.join()
            print("files saved at the end:", copy_new(runs, store), flush=True)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--step"]:
        return do_step(argv[1:])
    command = argv[argv.index("--") + 1:] if "--" in argv else []
    model, work = Path(os.environ.get("MODEL", "/weights/patram15")), Path(os.environ.get("WORK", "."))
    store = Path(os.environ["STORE"]) if os.environ.get("STORE") else None
    if os.environ.get("CARD") and argv[:1] != ["--dry"]:
        threading.Thread(target=card.watch, args=(lambda: os._exit(3), threading.Event()), daemon=True).start()
    if os.environ.get("FROM"):
        print(f"model files brought in {bring(Path(os.environ['FROM']), model, from_bucket(os.environ['BUCKET'])):.0f} seconds", flush=True)
    plan = ask_launch_script(model)
    same = lambda name: name.removeprefix("docker.io/").removeprefix("library/")
    if same(os.environ.get("IMAGE", plan.image)) != same(plan.image):
        raise SystemExit(f"The launch script wants image {plan.image}; this container is {os.environ['IMAGE']}. Change IMAGE in gpu/patram.sh.")
    put_in_place(plan.mounts)
    print("starting:", json.dumps(plan.command), flush=True)
    if argv[:1] == ["--dry"]:
        for src, dst in plan.mounts:
            print("in place:", dst, "<-", src, Path(dst).exists(), flush=True)
        return 0
    server = subprocess.Popen(plan.command, env=os.environ | {"HF_HUB_OFFLINE": "1"} | plan.env, cwd=plan.folder or None)
    try:
        url = f"http://127.0.0.1:{port_of(plan.command)}"
        ready = wait_until_ready(url, server)
        print(f"Patram ready after {ready:.0f} seconds", flush=True)
        if not command:
            return server.wait()
        if store:
            (work / "runs").mkdir(parents=True, exist_ok=True)
            (work / f"runs/server_{int(time.time())}.json").write_text(json.dumps(dict(image=plan.image, command=plan.command, seconds_to_ready=round(ready))), encoding="utf8")
        return run_with(server, url, command, work, store)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(30)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
