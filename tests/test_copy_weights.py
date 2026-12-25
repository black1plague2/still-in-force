import hashlib
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "gpu"))
from copy_weights import HashingReader, ranges, verify

DATA = bytes(range(256)) * 5000


class Dribble(io.BytesIO):
    """A network stream returns less than it is asked for."""

    def read(self, n=-1):
        return super().read(min(n, 777) if n > 0 else 777)


def test_full_chunks_from_a_slow_stream():
    r = HashingReader(Dribble(DATA))
    out = [r.read(100_000)]
    while out[-1]:
        out.append(r.read(100_000))
    assert all(len(c) == 100_000 for c in out[:-2])
    assert b"".join(out) == DATA
    verify("ok", r, len(DATA), hashlib.sha256(DATA).hexdigest())


def test_small_files_are_checked_with_their_git_hash():
    text = b"hello\n"
    r = HashingReader(io.BytesIO(text), len(text))
    r.read()
    verify("small", r, len(text), None, "ce013625030ba8dba906f756967f9e9ca394464a")
    with pytest.raises(RuntimeError, match="git hash"):
        verify("small", r, len(text), None, "0" * 40)


def test_short_or_changed_files_are_refused():
    r = HashingReader(Dribble(DATA[:-1]))
    r.read()
    with pytest.raises(RuntimeError, match="expected"):
        verify("short", r, len(DATA), None)
    r = HashingReader(Dribble(b"x" + DATA[1:]))
    r.read()
    with pytest.raises(RuntimeError, match="SHA-256"):
        verify("changed", r, len(DATA), hashlib.sha256(DATA).hexdigest())


@pytest.mark.parametrize("size", [5345889864, 4812910504, 32, 33, 100])
def test_parts_cover_every_byte_once(size):
    got = ranges(size)
    assert got[0][0] == 0 and got[-1][1] == size - 1 and len(got) <= 32
    assert all(b[0] == a[1] + 1 for a, b in zip(got, got[1:]))


def test_a_big_file_survives_lost_connections_and_a_wrong_byte_is_still_caught(monkeypatch):
    import requests
    import copy_weights as cw
    store, calls = {}, {"n": 0}

    class Blob:
        def __init__(self, name): self.name, self.metadata = name, {}
        def exists(self): return self.name in store
        def reload(self): self.size = len(store[self.name])
        def upload_from_file(self, f, timeout): store[self.name] = f.read()
        def compose(self, parts): store[self.name] = b"".join(store[p.name] for p in parts)
        def open(self, mode, chunk_size): return io.BytesIO(store[self.name])

    class Bucket:
        blob = staticmethod(Blob)

    class Reply:
        status_code = 206
        def __init__(self, raw): self.raw = raw
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def raise_for_status(self): pass

    def get(url, headers, **_):
        calls["n"] += 1
        a, b = map(int, headers["Range"][6:].split("-"))
        short = 5 if calls["n"] % 3 == 0 else 0            # every third connection drops early
        return Reply(Dribble(DATA[a:b + 1 - short]))

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(cw.time, "sleep", lambda s: None)
    monkeypatch.setattr(cw, "AT_ONCE", 1)
    reader, parts = cw.copy_big(Bucket, Blob("m"), "u", {}, len(DATA))
    verify("m", reader, len(DATA), hashlib.sha256(DATA).hexdigest())
    assert calls["n"] > len(parts) == 32
    store[parts[3].name] = b"x" + store[parts[3].name][1:]
    reader, _ = cw.copy_big(Bucket, Blob("m"), "u", {}, len(DATA))
    with pytest.raises(RuntimeError, match="SHA-256"):
        verify("m", reader, len(DATA), hashlib.sha256(DATA).hexdigest())
