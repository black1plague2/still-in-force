"""Stream the Patram 1.5 repository from Hugging Face into a private bucket, checking every SHA-256.

Runs inside a Cloud Run job. Nothing large is held in memory or on disk. Small files come first. A big file comes in
32 parts at once, is joined inside the bucket, and is then read back whole, so the hash is of what we really hold.
Needs BUCKET, and HF_TOKEN unless SOURCE is modelscope.

SOURCE=modelscope is the way out if Hugging Face sign up stays broken. It reads the same files from ModelScope, where
they are open, and still checks every byte against the hashes BharatGen published on Hugging Face, which anyone can
read without an account (kept in patram15_files.json).
"""
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

REPO = "bharatgenai/Patram1.5-7B"
CHUNK = 32 * 1024 * 1024
BIG, PARTS, AT_ONCE = 500_000_000, 32, 16       # the bucket can join at most 32 pieces in one go


class HashingReader:
    """File like wrapper that hashes and counts whatever the uploader reads."""

    def __init__(self, raw, size=0):
        self.raw, self.sha, self.size = raw, hashlib.sha256(), 0
        self.git = hashlib.sha1(b"blob %d\0" % size)      # how git names a small file

    def read(self, n=-1):
        parts, want = [], n
        while n < 0 or want > 0:
            part = self.raw.read(CHUNK if n < 0 else want)
            if not part:
                break
            parts.append(part)
            want -= len(part)
        data = b"".join(parts)
        self.sha.update(data)
        self.git.update(data)
        self.size += len(data)
        return data

    def tell(self):
        return self.size


def verify(name, reader, size, sha, git=None):
    if reader.size != size:
        raise RuntimeError(f"{name}: got {reader.size} bytes, expected {size}")
    if sha and reader.sha.hexdigest() != sha:
        raise RuntimeError(f"{name}: SHA-256 does not match")
    if not sha and git and reader.git.hexdigest() != git:
        raise RuntimeError(f"{name}: git hash does not match")


def ranges(size, parts=PARTS):
    """First and last byte of each part, both included."""
    step = -(-size // parts)
    return [(a, min(a + step, size) - 1) for a in range(0, size, step)]


def fetch_part(bucket, url, headers, name, first, last, tries=6):
    import requests

    blob, want = bucket.blob(name), last - first + 1
    if blob.exists():
        blob.reload()
        if blob.size == want:
            return blob
    for n in range(tries):
        try:
            with requests.get(url, headers=headers | {"Range": f"bytes={first}-{last}"}, stream=True, timeout=120) as r:
                r.raise_for_status()
                if r.status_code != 206:
                    raise RuntimeError(f"{name}: the site sent the whole file instead of a part")
                reader = HashingReader(r.raw)
                blob.chunk_size = CHUNK // 4
                blob.upload_from_file(reader, timeout=600)
            if reader.size != want:
                raise OSError(f"got {reader.size} bytes, expected {want}")
            print("part", name, flush=True)
            return blob
        except Exception as e:          # mostly a lost connection, which comes in many kinds; the hash at the end decides
            print("again", name, type(e).__name__, flush=True)
            time.sleep(5 * (n + 1))
    raise RuntimeError(f"{name}: gave up after {tries} tries")


def copy_big(bucket, blob, url, headers, size):
    """Bring one file in parts, join them, and read the joined file back for its hash."""
    names = [f"parts/{blob.name}.{size}.{i:02d}" for i in range(PARTS)]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        parts = list(pool.map(lambda x: fetch_part(bucket, url, headers, x[0], *x[1]), zip(names, ranges(size))))
    blob.compose(parts)
    reader = HashingReader(None, size)
    with blob.open("rb", chunk_size=CHUNK) as f:
        reader.raw = f
        while reader.read(CHUNK):
            pass
    return reader, parts


def main():
    import requests
    from google.cloud import storage

    mirror = os.environ.get("SOURCE") == "modelscope"
    headers = {} if mirror else {"Authorization": "Bearer " + os.environ["HF_TOKEN"].strip()}
    bucket = storage.Client().bucket(os.environ["BUCKET"])
    # BharatGen's own list of files and hashes, read once and kept in gpu/patram15_files.json, so the version is fixed
    info = json.loads(bucket.blob("patram15_files.json").download_as_bytes())
    revision = info["sha"]
    base = f"https://modelscope.cn/models/{REPO}/resolve/master" if mirror else f"https://huggingface.co/{REPO}/resolve/{revision}"
    for item in sorted(info["siblings"], key=lambda x: x["size"]):
        if mirror and item["rfilename"] == ".gitattributes":
            continue
        name, size = item["rfilename"], item["size"]
        sha = (item.get("lfs") or {}).get("sha256")
        blob = bucket.blob(f"patram15/{name}")
        if blob.exists():
            blob.reload()
            if blob.size == size and (blob.metadata or {}).get("verified") == "yes":
                print("have", name, flush=True)
                continue
        url = f"{base}/{name}"
        parts = []
        blob.metadata = {"revision": revision, "verified": "no"}
        if size > BIG:
            reader, parts = copy_big(bucket, blob, url, headers, size)
        else:
            with requests.get(url, headers=headers, stream=True, timeout=120) as r:
                r.raise_for_status()
                r.raw.decode_content = True
                reader = HashingReader(r.raw, size)
                blob.chunk_size = CHUNK
                blob.upload_from_file(reader, timeout=600)
        verify(name, reader, size, sha, item.get("blobId"))
        blob.metadata = {"revision": revision, "verified": "yes"}
        blob.patch()
        for part in parts:
            part.delete()
        print("copied", name, size, flush=True)
    bucket.blob("patram15/REVISION").upload_from_string(revision)
    print("done", revision, flush=True)


if __name__ == "__main__":
    main()
