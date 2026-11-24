"""Remwa Avatars logo files (logo v5, chosen by Aaron 2026-11-24: "the speaking R", small eye, ink).

    uv run --no-project --python 3.12 --with resvg-py --with pillow==11.0.0 python tools/design/make_logo.py

The mark is one shape: a solid R whose bowl's right edge is a side profile (brow, nose, lips,
chin), the leg its neck, the eye a hole. A letter first, a face that speaks second. One flat
colour, no gradient, so it works in ink, in white and as a single-colour stamp; the eye is a cut
(even-odd), so the ground shows through on any colour. Drawn on a 64 grid.

Writes:
    apps/web/public/brand/remwa-mark.svg        ink mark, transparent ground
    apps/web/public/brand/remwa-mark-white.svg  white mark for dark grounds
    apps/web/src/app/icon.svg                   favicon: white mark on an ink tile (no blue: Aaron, 2026-11-24)
    apps/web/src/app/favicon.ico                the same at 16, 32 and 48 px
    apps/web/src/app/apple-icon.png             the same at 180 px (iOS home screen)
The React component (LogoMark in apps/web/src/app/_landing/icons.tsx) carries the same path.
"""
import io
from pathlib import Path

import resvg_py
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "apps" / "web" / "public" / "brand"
APP = ROOT / "apps" / "web" / "src" / "app"

INK, WHITE = "#14181F", "#FFFFFF"
# The R and its profile, then the eye as a second subpath cut out by the even-odd rule.
MARK = ("M12 56V12.5C12 10 14 8 16.5 8H36C44.6 8 49.6 12.6 49.6 19.2V22.4"
        "L53.6 27.6C54.2 28.4 53.8 29.4 52.8 29.5L49.8 29.8"
        "C50.6 30.6 50.6 31.6 49.9 32.2C50.6 33 50.5 34 49.8 34.6"
        "C49.6 38.6 47 41.2 42.2 41.2H33.4L52 56H40.8L22.6 41.6V56Z"
        "M41 18.3A2.1 2.1 0 1 0 41 22.5A2.1 2.1 0 1 0 41 18.3Z")
VIEWBOX = "9 8 48 48"  # the mark's bounds (x 12 to 53.8, y 8 to 56), squared and centred


def mark_svg(fill: str) -> str:
    return (f'<svg width="48" height="48" viewBox="{VIEWBOX}" fill="none" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="Remwa Avatars">\n<path d="{MARK}" fill="{fill}" fill-rule="evenodd"/>\n</svg>\n')


def tile_svg() -> str:
    return ('<svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">\n'
            f'<rect width="64" height="64" rx="15" fill="{INK}"/>\n'
            f'<g transform="translate(5 4) scale(0.84)"><path d="{MARK}" fill="{WHITE}" fill-rule="evenodd"/></g>\n'
            '</svg>\n')


def png(svg: str, px: int) -> Image.Image:
    data = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=px, height=px))
    return Image.open(io.BytesIO(data)).convert("RGBA")


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{path.relative_to(ROOT)}: {path.stat().st_size} bytes")


def main() -> None:
    BRAND.mkdir(parents=True, exist_ok=True)
    write_text(BRAND / "remwa-mark.svg", mark_svg(INK))
    write_text(BRAND / "remwa-mark-white.svg", mark_svg(WHITE))
    tile = tile_svg()
    write_text(APP / "icon.svg", tile)
    # Each ICO size rendered from the vector, not scaled down from one bitmap, so 16 px stays sharp.
    frames = [png(tile, s) for s in (16, 32, 48)]
    ico = APP / "favicon.ico"
    frames[-1].save(ico, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)], append_images=frames[:-1])
    print(f"{ico.relative_to(ROOT)}: {ico.stat().st_size} bytes")
    apple = APP / "apple-icon.png"
    png(tile, 180).save(apple, optimize=True)
    print(f"{apple.relative_to(ROOT)}: {apple.stat().st_size} bytes")


if __name__ == "__main__":
    main()
