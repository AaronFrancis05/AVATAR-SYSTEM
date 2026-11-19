"""Remwa Avatars logo files (logo v4, chosen by Aaron 2026-11-19: A2 with a realistic portrait).

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/make_logo.py

The mark: the content frame with the avatar inset breaking out of its corner (28-unit grid, from
Figma "Logo / Inset mark"), the inset holding Amara, stock avatar AV-01 (our own render, no real
person's likeness). A portrait does not survive 16 px, so the favicon keeps the geometric figure.

Writes apps/web/public/brand/:
    remwa-inset.webp        Amara cropped to the inset (head and shoulders on interpreter blue)
    remwa-mark.svg          the mark, portrait embedded, for use anywhere at 32 px and up
    remwa-mark-white.svg    the same on blue or dark grounds: white frame, white ring round the inset
    remwa-mark-small.svg    the geometric mark for 16 to 24 px
and apps/web/src/app/icon.svg (the favicon: geometric mark on a white tile).
"""
import base64
import io
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PORTRAIT = ROOT / "avatar-assets" / "renders" / "marketing" / "AV-01" / "portrait.png"
BRAND = ROOT / "apps" / "web" / "public" / "brand"
ICON = ROOT / "apps" / "web" / "src" / "app" / "icon.svg"

INK, BLUE, WHITE = "#14181F", "#1F4FD8", "#FFFFFF"
FRAME = ("M19.6875 3.17188C22.5266 3.17188 24.8281 5.47341 24.8281 8.3125V11.0889C24.4436 10.9899 24.0404 10.9375 "
         "23.625 10.9375H22.4219V8.3125C22.4219 6.80235 21.1977 5.57812 19.6875 5.57812H5.6875C4.17735 5.57812 "
         "2.95312 6.80235 2.95312 8.3125V17.0625C2.95312 18.5727 4.17735 19.7969 5.6875 19.7969H11.8125V21C11.8125 "
         "21.4154 11.8649 21.8186 11.9639 22.2031H5.6875C2.84841 22.2031 0.546875 19.9016 0.546875 17.0625V8.3125C0.546875 "
         "5.47341 2.84841 3.17188 5.6875 3.17188H19.6875Z")
INSET = dict(x=13.5625, y=12.6875, w=13.125, h=11.375, r=3.0625)
FIGURE = ('<circle cx="20.125" cy="16.85" r="2.05" fill="{c}"/>'
          '<path d="M16.95 24.0625V23.1C16.95 21.25 18.37 20.05 20.125 20.05C21.88 20.05 23.3 21.25 23.3 23.1V24.0625Z" fill="{c}"/>')


def inset_image() -> bytes:
    """Amara, head and shoulders, at the inset's aspect ratio, on interpreter blue."""
    im = Image.open(PORTRAIT).convert("RGBA")
    w = 1040
    h = round(w * INSET["h"] / INSET["w"])
    x0, y0 = (im.width - w) // 2, 150
    crop = im.crop((x0, y0, x0 + w, y0 + h))
    bg = Image.new("RGBA", crop.size, (31, 79, 216, 255))
    bg.alpha_composite(crop)
    out = io.BytesIO()
    bg.convert("RGB").resize((416, round(416 * h / w)), Image.LANCZOS).save(out, "WEBP", quality=86, method=6)
    return out.getvalue()


def portrait_mark(frame: str, ring: str | None, href: str) -> str:
    i = INSET
    ring_el = (f'<rect x="{i["x"] - 0.45}" y="{i["y"] - 0.45}" width="{i["w"] + 0.9}" height="{i["h"] + 0.9}" '
               f'rx="{i["r"] + 0.45}" fill="{ring}"/>') if ring else ""
    return (f'<svg width="28" height="28" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="Remwa Avatars">\n'
            f'<defs><clipPath id="inset"><rect x="{i["x"]}" y="{i["y"]}" width="{i["w"]}" height="{i["h"]}" rx="{i["r"]}"/></clipPath></defs>\n'
            f'<path d="{FRAME}" fill="{frame}"/>\n{ring_el}\n'
            f'<rect x="{i["x"]}" y="{i["y"]}" width="{i["w"]}" height="{i["h"]}" rx="{i["r"]}" fill="{BLUE}"/>\n'
            f'<image href="{href}" x="{i["x"]}" y="{i["y"]}" width="{i["w"]}" height="{i["h"]}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#inset)"/>\n</svg>\n')


def geometric(frame: str, inset: str, figure: str) -> str:
    i = INSET
    return (f'<path d="{FRAME}" fill="{frame}"/>\n'
            f'<rect x="{i["x"]}" y="{i["y"]}" width="{i["w"]}" height="{i["h"]}" rx="{i["r"]}" fill="{inset}"/>\n'
            + FIGURE.format(c=figure) + "\n")


def main():
    BRAND.mkdir(parents=True, exist_ok=True)
    webp = inset_image()
    (BRAND / "remwa-inset.webp").write_bytes(webp)
    data = "data:image/webp;base64," + base64.b64encode(webp).decode()
    (BRAND / "remwa-mark.svg").write_text(portrait_mark(INK, None, data), encoding="utf-8", newline="\n")
    (BRAND / "remwa-mark-white.svg").write_text(portrait_mark(WHITE, WHITE, data), encoding="utf-8", newline="\n")
    (BRAND / "remwa-mark-small.svg").write_text(
        '<svg width="28" height="28" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" '
        'aria-label="Remwa Avatars">\n' + geometric(INK, BLUE, WHITE) + "</svg>\n", encoding="utf-8", newline="\n")
    ICON.write_text(
        '<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">\n'
        '<rect width="32" height="32" rx="7" fill="#FFFFFF"/>\n'
        '<g transform="translate(16 16) scale(0.95) translate(-13.62 -13.62)">\n'
        + geometric(INK, BLUE, WHITE) + "</g>\n</svg>\n", encoding="utf-8", newline="\n")
    for f in sorted(BRAND.glob("remwa-*")):
        print(f"{f.name}: {f.stat().st_size} bytes")


if __name__ == "__main__":
    main()
