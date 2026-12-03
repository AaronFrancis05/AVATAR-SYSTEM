"""Download the pinned Blender add-ons and CC0 asset packs, verify them, install the add-ons.

    python tools/blender/install_addons.py --dest <empty folder> [--blender <blender.exe>] [--packs]

--packs also unpacks the CC0 packs into MPFB's user data folder with MPFB's own extractor (what its
"Load pack" button does), enables both add-ons and saves Blender's preferences: a fresh machine,
such as the CI runner (prompt B2), can then build avatars headless.

Every file is pinned by SHA-256 in tools/blender/addons.lock.json. A file with no pin is
downloaded and its hash printed, so the first run records what was reviewed; after that a
changed file is refused. Only CC0 packs belong in the lock file: see LICENSES.yaml.

CI does not wait on the MakeHuman servers (281 MB at under 250 kB/s): the workflow first downloads
the same zips from this repo's `ci-packs-v1` release, and this script then only checks their hashes.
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
DEFAULT_BLENDER = (r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe" if sys.platform == "win32"
                   else "blender")
ADDONS = ("bl_ext.user_default.vrm", "bl_ext.user_default.mpfb")
# Run inside Blender: unpack each pack zip given after "--" with MPFB's extractor, then enable the
# add-ons and save preferences (both add-ons fail to load without their saved preferences).
UNPACK_PY = """
import sys, bpy
for m in %r:
    bpy.ops.preferences.addon_enable(module=m)
from bl_ext.user_default.mpfb.services import AssetService, LocationService
target = LocationService.get_user_data()
for z in sys.argv[sys.argv.index("--") + 1:]:
    problem = AssetService.fix_and_extract_asset_pack_zip(z, target)
    if problem:
        sys.exit("pack " + z + ": " + problem)
    print("UNPACKED", z, "->", target)
bpy.ops.wm.save_userpref()
""" % (ADDONS,)
AGENT = {"User-Agent": "avatar-system-build"}
SLOW_AFTER_S, MIN_BYTES_PER_S = 60, 50_000  # MakeHuman sends about 220 kB/s; a stall is far below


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
        started, got, shown = time.monotonic(), 0, 0
        with open(part, "ab" if resumed else "wb") as out:
            while block := reply.read(1 << 16):  # small, so a timeout loses little
                out.write(block)
                got += len(block)
                elapsed = time.monotonic() - started
                if got - shown >= 25_000_000:
                    shown = got
                    print(f"  {part.name}: {(have + got) / 1e6:.0f} of {total / 1e6:.0f} MB", flush=True)
                # A trickle never trips the read timeout: give up on this server and try the next.
                if elapsed > SLOW_AFTER_S and got / elapsed < MIN_BYTES_PER_S:
                    raise OSError(f"too slow ({got / elapsed / 1e3:.0f} kB/s)")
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
    parser.add_argument("--packs", action="store_true", help="also unpack the packs into MPFB and enable the add-ons")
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
    if args.packs:
        subprocess.run(
            [args.blender, "--background", "--python-exit-code", "1", "--python-expr", UNPACK_PY,
             "--", *[str(args.dest / entry["file"]) for entry in lock["packs"]]],
            check=True,
        )


if __name__ == "__main__":
    main()
