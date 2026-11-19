"""Copy the landing-page media from the render folders into apps/web/public/landing.

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/publish_landing_assets.py

Sources (git-ignored renders, made by infra/modal/desk_app.py and blender_app.py::marketing):
    avatar-assets/renders/marketing/desk/web-hero/   the studio-desk hero (hero v3, approved 2026-11-19)
    avatar-assets/renders/marketing/AV-01/portrait.png  Amara, transparent, for the use-case grid
Writes apps/web/public/landing/: hero/ (loop, intro, posters, scroll/0001-0045.webp) and amara.webp.
A rerun replaces the folder, so the site never keeps a stale frame.
"""
import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
HERO = ROOT / "avatar-assets" / "renders" / "marketing" / "desk" / "web-hero"
AMARA = ROOT / "avatar-assets" / "renders" / "marketing" / "AV-01" / "portrait.png"
OUT = ROOT / "apps" / "web" / "public" / "landing"

KEEP = ("hero-loop.webm", "hero-loop.mp4", "intro.webm", "intro.mp4", "hero-poster.webp",
        "hero-poster-mobile.webp", "hero-still-reduced-motion.webp")


def main():
    missing = [n for n in KEEP if not (HERO / n).exists()] + ([] if (HERO / "scroll").is_dir() else ["scroll/"])
    if missing or not AMARA.exists():
        raise SystemExit(f"missing sources: {missing or AMARA}")
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "hero").mkdir(parents=True)
    for name in KEEP:
        shutil.copy2(HERO / name, OUT / "hero" / name)
    shutil.copytree(HERO / "scroll", OUT / "hero" / "scroll")
    img = Image.open(AMARA).convert("RGBA")
    img.thumbnail((720, 900))
    img.save(OUT / "amara.webp", quality=84, method=6)
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"landing assets: {sum(1 for f in OUT.rglob('*') if f.is_file())} files, {total // 1024} KB -> {OUT}")


if __name__ == "__main__":
    main()
