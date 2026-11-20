"""Fetch the free outside assets the landing v5 scenes use, into avatar-assets/assets/third_party/.

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/fetch_outside_assets.py

Aaron, 2026-11-19: "make use of external assets", free licensed only. Every source is listed in
avatar-assets/assets/LICENSES.yaml (POLYHAVEN-PROPS, POLYHAVEN-HDRI, 3DICONS). The folder is
git-ignored (about 50 MB of textures); this script rebuilds it. Files already present are skipped.

    third_party/polyhaven/<id>/        Poly Haven models, glTF with 1k textures, CC0, plus info.json (authors)
    third_party/polyhaven/hdri/        studio_small_09 at 1k, CC0
    third_party/3dicons/<name>.png     3dicons by realvjy (3dicons.co), CC0, "color" style, dynamic angle,
                                       400 px; the white backdrop keyed out to transparency here
"""
import json
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "avatar-assets" / "assets" / "third_party"
UA = {"User-Agent": "remwa-avatars-asset-fetch"}

PROPS = [
    "SchoolDesk_01", "SchoolChair_01", "standing_chalkboard_01", "book_encyclopedia_set_01", "alarm_clock_01",
    "medical_box", "clipboard", "potted_plant_01",
    "vintage_video_camera", "Megaphone_01", "flood_lights",
    "CashRegister_01", "wicker_basket_01", "food_avocado_01", "bananas", "potted_plant_04",
]
HDRI = "studio_small_09"
ICONS_CDN = "https://bvconuycpdvgzbvbkijl.supabase.co/storage/v1/object/public/sizes/{slug}/dynamic/400/color.webp"
ICONS = {  # name: 3dicons slug
    "chat-bubble": "eec43d-chat-bubble", "notebook": "628100-notebook", "heart": "1acc3d-heart",
    "megaphone": "313578-megaphone", "bag": "f71a3e-bag", "shield": "b91186-shield", "mic": "fddbbc-mic",
    "video-cam": "b1dccf-video-cam", "bulb": "ddbd61-bulb", "headphone": "b81ead-headphone", "lab": "56180e-lab",
    "rocket": "744cc0-rocket", "tick": "1b714e-tick", "file-text": "65d841-file-text", "link": "2d9fa2-link",
    "lock": "457612-lock", "star": "17125d-star", "calender": "0ef25b-calender", "map-pin": "1858b9-map-pin",
    "computer": "5f20be-computer", "mobile": "1fded0-mobile",
}


def get(url):
    err = None
    for _ in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180).read()
        except Exception as e:  # network hiccups: retry
            err = e
    raise err


def save(path, url):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(get(url))


def polyhaven():
    for a in PROPS:
        g = json.loads(get(f"https://api.polyhaven.com/files/{a}"))["gltf"]["1k"]["gltf"]
        d = OUT / "polyhaven" / a
        save(d / Path(g["url"]).name, g["url"])
        for rel, inc in g.get("include", {}).items():
            save(d / rel, inc["url"])
        info = json.loads(get(f"https://api.polyhaven.com/info/{a}"))
        (d / "info.json").write_text(json.dumps({"id": a, "name": info.get("name"), "authors": info.get("authors"),
                                                 "license": "CC0", "source": f"https://polyhaven.com/a/{a}"},
                                                indent=1, ensure_ascii=False), encoding="utf-8")
        print("polyhaven", a)
    url = json.loads(get(f"https://api.polyhaven.com/files/{HDRI}"))["hdri"]["1k"]["hdr"]["url"]
    save(OUT / "polyhaven" / "hdri" / f"{HDRI}_1k.hdr", url)
    print("hdri", HDRI)


def key_white(rgb):
    """The CDN renders sit on white: flood-fill the backdrop from the corners, keep white inside the icon."""
    w, h = rgb.size
    key = rgb.copy()
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        if sum(key.getpixel(seed)) > 700:
            ImageDraw.floodfill(key, seed, (255, 0, 255), thresh=40)
    mask = Image.new("L", (w, h), 255)
    kp, mp = key.load(), mask.load()
    for y in range(h):
        for x in range(w):
            if kp[x, y] == (255, 0, 255):
                mp[x, y] = 0
    mask = mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    out = rgb.convert("RGBA")
    out.putalpha(mask)
    return out


def icons():
    d = OUT / "3dicons"
    d.mkdir(parents=True, exist_ok=True)
    for name, slug in ICONS.items():
        p = d / f"{name}.png"
        if p.exists():
            continue
        raw = d / f"{name}.webp"
        save(raw, ICONS_CDN.format(slug=slug))
        key_white(Image.open(raw).convert("RGB")).save(p)
        raw.unlink()
        print("3dicons", name)


if __name__ == "__main__":
    polyhaven()
    icons()
