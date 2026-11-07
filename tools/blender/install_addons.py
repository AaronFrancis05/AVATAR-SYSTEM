"""Download the pinned Blender add-ons and CC0 asset packs, verify them, install the add-ons.

    python tools/blender/install_addons.py --dest <empty folder> [--blender <blender.exe>]

Every file is pinned by SHA-256 in tools/blender/addons.lock.json. A file with no pin is
downloaded and its hash printed, so the first run records what was reviewed; after that a
changed file is refused. Only CC0 packs belong in the lock file: see LICENSES.yaml.
"""
import argparse
import hashlib
import http.client
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

LOCK = Path(__file__).with_name("addons.lock.json")
DEFAULT_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
AGENT = {"User-Agent": "avatar-system-build"}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_once(url, part):
    """Download or resume into `part`. Returns True once the full length has arrived."""
    have = part.stat().st_size if part.exists() else 0
    headers = dict(AGENT, Range=f"bytes={have}-") if have else AGENT
    try:
        reply = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as error:
        if error.code == 416:  # nothing left to send: the file is already complete
            return True
        raise
    with reply:
        resumed = reply.status == 206
        length = int(reply.headers.get("Content-Length") or 0)
        total = have + length if resumed else length
        with open(part, "ab" if resumed else "wb") as out:
            while block := reply.read(1 << 16):  # small, so a timeout loses little
                out.write(block)
    return not total or part.stat().st_size == total


def fetch(urls, target, attempts=30):
    """Resume through dropped connections. The MakeHuman file servers are unreliable."""
    part = target.with_name(target.name + ".part")
    errors = []
    for attempt in range(attempts):
        url = urls[attempt % len(urls)]
        try:
            if fetch_once(url, part):
                if target.suffix == ".zip":
                    with zipfile.ZipFile(part) as archive:
                        broken = archive.testzip()
                    if broken:
                        raise RuntimeError(f"corrupt member {broken} in {part.name}")
                part.replace(target)
                return
        except (OSError, http.client.HTTPException) as error:
            errors.append(f"{url}: {error}")
            print(f"  retry {attempt + 1}: {error}", flush=True)
        time.sleep(min(2 + attempt, 15))
    raise RuntimeError(f"gave up on {target.name}: " + "; ".join(errors[-3:]))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--blender", default=DEFAULT_BLENDER)
    parser.add_argument("--download-only", action="store_true")
    args = parser.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    args.dest.mkdir(parents=True, exist_ok=True)
    changed = False
    for entry in lock["extensions"] + lock["packs"]:
        target = args.dest / entry["file"]
        if not target.exists():
            fetch(entry["urls"], target)
        actual = sha256(target)
        if entry.get("sha256") not in (None, actual):
            sys.exit(f"HASH MISMATCH {entry['file']}: expected {entry['sha256']}, got {actual}")
        if entry.get("sha256") is None:
            entry["sha256"] = actual
            changed = True
        print(f"{target.stat().st_size / 1e6:9.1f} MB  {actual[:16]}  {entry['licence']:<14} {entry['file']}", flush=True)
        LOCK.write_text(json.dumps(lock, indent=2) + chr(10), encoding="utf-8")  # pin as we go
    if changed:
        print("pinned new hashes in", LOCK.name)
    if args.download_only:
        return
    for entry in lock["extensions"]:
        subprocess.run(
            [args.blender, "--command", "extension", "install-file", "-r", "user_default", "-e",
             str(args.dest / entry["file"])],
            check=True,
        )


if __name__ == "__main__":
    main()
