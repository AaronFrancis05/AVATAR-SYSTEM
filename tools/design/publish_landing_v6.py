"""Build the landing v6 media into apps/web/public/landing/v6.

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/publish_landing_v6.py

Landing v6 (2026-12-08) replaces the 3D islands and clay icons with real pictures:

    photos     three documentary photographs of Uganda, CC0 or public domain only, so the site carries no
               credit line (Aaron's rule); each one listed in avatar-assets/assets/LICENSES.yaml (LANDING-PHOTOS).
               Downloaded once into avatar-assets/assets/third_party/photos/ (git-ignored).
    amara      Amara's shipped idle loop (renders/marketing/AV-01/loop, 270 transparent PNGs from
               render_marketing.py) laid on the session-frame colour: MP4 (H.264) and WebM (VP9) plus a poster.
    lesson     Daniel's rendered lesson clip (renders/marketing/AV-02/lesson/web), copied as is.

Needs ffmpeg on PATH. Files already present are rebuilt; downloads are cached.
"""
import shutil
import subprocess
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "avatar-assets" / "assets" / "third_party" / "photos"
RENDERS = ROOT / "avatar-assets" / "renders" / "marketing"
OUT = ROOT / "apps" / "web" / "public" / "landing" / "v6"
UA = {"User-Agent": "remwa-avatars-asset-fetch"}
FRAME_BG = "0xD6E0F3"  # --sky in landing.module.css, the session frame's ground

# name: original file on Wikimedia Commons (both CC0 / public domain, checked 2026-12-08)
PHOTOS = {
    "classroom": "https://commons.wikimedia.org/wiki/Special:FilePath/School_Health_Reading_Program,_Uganda_(24768454277).jpg",
    "clinic": "https://commons.wikimedia.org/wiki/Special:FilePath/Uganda_Nutrition_(41809766381).jpg",
    "market": "https://commons.wikimedia.org/wiki/Special:FilePath/Kampala_Market.jpg",
}
WIDTHS = (1600, 800)


def get(url):
    err = None
    for _ in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180).read()
        except Exception as e:  # network hiccups: retry
            err = e
    raise err


def photos():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, url in PHOTOS.items():
        src = CACHE / f"{name}.jpg"
        if not src.exists():
            src.write_bytes(get(url))
        im = Image.open(src).convert("RGB")
        for w in WIDTHS:
            h = round(im.height * w / im.width)
            im.resize((w, h), Image.LANCZOS).save(OUT / f"{name}-{w}.webp", quality=78, method=6)
        print("photo", name, im.size)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def amara():
    frames = RENDERS / "AV-01" / "loop"
    n = len(list(frames.glob("*.png")))
    if n == 0:
        raise SystemExit(f"no frames in {frames}: run render_marketing.py first")
    # The loop is 720 x 720, transparent; lay it on the frame colour at 24 fps.
    src = ["-framerate", "24", "-i", str(frames / "%04d.png")]
    flat = f"color=c={FRAME_BG}:s=720x720:r=24[bg];[bg][0:v]overlay=shortest=1,format=yuv420p"
    ffmpeg(*src, "-filter_complex", flat, "-c:v", "libx264", "-crf", "26", "-preset", "slow",
           "-movflags", "+faststart", "-an", str(OUT / "amara-loop.mp4"))
    ffmpeg(*src, "-filter_complex", flat, "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-an",
           str(OUT / "amara-loop.webm"))
    ffmpeg("-i", str(OUT / "amara-loop.mp4"), "-frames:v", "1", "-q:v", "80", str(OUT / "amara-poster.webp"))
    print("amara loop", n, "frames")


def lesson():
    web = RENDERS / "AV-02" / "lesson" / "web"
    for f in ("lesson.mp4", "lesson.webm", "lesson-poster.webp"):
        shutil.copyfile(web / f, OUT / f)
    print("lesson copied")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    photos()
    amara()
    lesson()
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:28} {f.stat().st_size // 1024:>5} KB")
