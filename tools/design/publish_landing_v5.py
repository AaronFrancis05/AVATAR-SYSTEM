"""Copy landing v5 media into apps/web/public/landing/v5 as transparent WebP.

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/publish_landing_v5.py

Inputs:
    avatar-assets/renders/marketing/audiences/{hero,education,health,media,service}.png
        from scripts/blender/export/render_audience_scenes.py (transparent, shadow catcher)
    avatar-assets/assets/third_party/3dicons/<name>.png  (tools/design/fetch_outside_assets.py, CC0)
    avatar-assets/renders/marketing/AV-0x/portrait.png   (our stock avatars, to apps/web/public/avatars)
"""
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
RENDERS = ROOT / "avatar-assets" / "renders" / "marketing" / "audiences"
ICONS = ROOT / "avatar-assets" / "assets" / "third_party" / "3dicons"
OUT = ROOT / "apps" / "web" / "public" / "landing" / "v5"
AVATAR_OUT = ROOT / "apps" / "web" / "public" / "avatars"
PORTRAITS = ROOT / "avatar-assets" / "renders" / "marketing"
AVATARS = ["AV-01", "AV-02"]  # stock avatars: transparent head-and-shoulders portraits for the app
SCENES = {"hero": 1600, "education": 1000, "health": 1000, "media": 1000, "service": 1000}
PROPS = ["chat-bubble", "notebook", "heart", "megaphone", "bag", "mic", "computer", "file-text", "link",
         "shield", "bulb", "calender", "map-pin", "rocket", "star"]


def soften_floor(im, fade=0.08, floor=8):
    """The shadow catcher leaves a faint ambient shadow over the whole floor, which shows the image's
    rectangle on the page. Drop alpha below `floor` and fade alpha to zero over the outer `fade` of each edge."""
    w, h = im.size
    a = im.getchannel("A").point(lambda v: 0 if v < floor else v)
    edge = Image.new("L", (w, h), 0)
    px = edge.load()
    fx, fy = int(w * fade), int(h * fade)
    for y in range(h):
        ty = min(1.0, y / fy, (h - 1 - y) / fy)
        for x in range(w):
            px[x, y] = int(255 * max(0.0, min(ty, x / fx, (w - 1 - x) / fx, 1.0)))
    im.putalpha(ImageChops.multiply(a, edge))
    return im


def webp(src, dst, width, quality, scene=False):
    im = Image.open(src).convert("RGBA")
    if scene:
        im = soften_floor(im)
    if im.width != width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "WEBP", quality=quality, method=6)
    return dst.stat().st_size


def main():
    total = 0
    for name, w in SCENES.items():
        total += webp(RENDERS / f"{name}.png", OUT / f"{name}.webp", w, 84, scene=True)
    for name in PROPS:
        total += webp(ICONS / f"{name}.png", OUT / "props" / f"{name}.webp", 320, 86)
    for spec in AVATARS:
        im = Image.open(PORTRAITS / spec / "portrait.png").convert("RGBA")
        cut = ROOT / "avatar-assets" / "renders" / "marketing" / spec / "portrait-cut.png"
        im.crop(im.getchannel("A").getbbox()).save(cut)
        total += webp(cut, AVATAR_OUT / f"{spec}.webp", 640, 86)
    print(f"{len(SCENES) + len(PROPS) + len(AVATARS)} files, {total / 1e6:.2f} MB -> {OUT}")


if __name__ == "__main__":
    main()
