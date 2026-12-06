import gzip
import os
import shutil
import subprocess
import time

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


def remote_size(url, timeout=60):
    try:
        out = subprocess.run(
            ["curl", "-sIL", "--max-time", str(timeout), "-A", UA, url], capture_output=True, text=True
        ).stdout
        sizes = [int(line.split(":")[1]) for line in out.splitlines() if line.lower().startswith("content-length")]
        return sizes[-1] if sizes else None
    except Exception:
        return None


def download(url, dest, size=None, retries=5, max_time=7200, quiet=True):
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    if os.path.exists(dest) and (size is None or os.path.getsize(dest) == size):
        return dest
    part = dest + ".part"
    last = ""
    for attempt in range(retries):
        cmd = [
            "curl",
            "-L",
            "--fail",
            "-sS",
            "-C",
            "-",
            "--connect-timeout",
            "40",
            "--max-time",
            str(max_time),
            "--speed-limit",
            "20000",
            "--speed-time",
            "90",
            "-A",
            UA,
            "-o",
            part,
            url,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        got = os.path.getsize(part) if os.path.exists(part) else 0
        if r.returncode == 0 and (size is None or got == size):
            os.replace(part, dest)
            return dest
        last = (r.stderr or "").strip()[-200:]
        if r.returncode == 33 or "416" in last or (size is not None and got > size):
            if os.path.exists(part):
                os.remove(part)
        if not quiet:
            print("  retry %d for %s: %s" % (attempt + 1, os.path.basename(dest), last))
        time.sleep(4 + 6 * attempt)
    raise IOError("download failed: %s (%s)" % (url, last))


def gunzip(path):
    if not path.endswith(".gz"):
        return path
    out = path[:-3]
    with gzip.open(path, "rb") as f, open(out, "wb") as g:
        shutil.copyfileobj(f, g, 1 << 22)
    os.remove(path)
    return out
