"""Is the graphics card there? Asked in a fresh process each time, because a program that once saw no card never looks again.

  python card.py            one line about the card; exit code 1 when it cannot be used
"""
import ctypes
import glob
import subprocess
import sys
import threading
import time


def look() -> tuple[bool, str]:
    """Both ways that programs find a card: CUDA itself, and the driver's own list, which vLLM uses."""
    said, good = [], True
    for name, lib, start, count in (("cuda", "libcuda.so.1", lambda x: x.cuInit(0), lambda x, n: x.cuDeviceGetCount(n)),
                                    ("driver", "libnvidia-ml.so.1", lambda x: x.nvmlInit_v2(), lambda x, n: x.nvmlDeviceGetCount_v2(n))):
        n = ctypes.c_int(0)
        try:
            x = ctypes.CDLL(lib)
            code = start(x) or count(x, ctypes.byref(n))
            said.append(f"{name} {n.value} (code {code})")
        except (OSError, AttributeError) as e:
            code = str(e)
            said.append(f"{name} missing: {e}")
        good = good and code == 0 and n.value > 0
    return good, ", ".join([*said, "devices " + (" ".join(sorted(glob.glob("/dev/nvidia*"))) or "none")])


def ask() -> tuple[bool, str]:
    try:
        r = subprocess.run([sys.executable, __file__], capture_output=True, text=True, timeout=60)
        return r.returncode == 0, (r.stdout or r.stderr).strip()[-400:]
    except subprocess.TimeoutExpired:
        return False, "the card did not answer in 60 seconds"


def watch(gone, stop: threading.Event, every: float = 15, patience: int = 4, ask=ask) -> None:
    """Print each change in the card's state. After several misses in a row call gone(), so nobody pays for a machine without a card."""
    start, before, misses = time.time(), None, 0
    while not stop.is_set():
        good, said = ask()
        if said != before:
            print(f"card after {time.time() - start:.0f} s:", "ok," if good else "NOT USABLE,", said, flush=True)
            before = said
        misses = 0 if good else misses + 1
        if misses >= patience:
            print("The card stayed away. Stopping.", flush=True)
            gone()
            return
        stop.wait(every)


if __name__ == "__main__":
    ok, line = look()
    print(line)
    sys.exit(not ok)
