"""Screen images for the audience scenes: our stock avatars on device screens, mid-session.

    uv run --no-project --python 3.12 --with pillow==11.0.0 python tools/design/make_screen_textures.py

Each image is what a device in render_audience_scenes.py shows: an avatar (our own render, AV-01
Amara or AV-02 Daniel) on interpreter blue, a LIVE pill, and the caption band. Captions reuse the
lines already on the site; the Luganda and Swahili lines still need the native-speaker check (PLAN.md).

Writes avatar-assets/renders/marketing/audiences/screens/<name>.png
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
RENDERS = ROOT / "avatar-assets" / "renders" / "marketing"
OUT = RENDERS / "audiences" / "screens"
FONT = "C:/Windows/Fonts/arialbd.ttf"
BLUE, BAND, RED, WHITE = (31, 79, 216), (16, 18, 21), (229, 50, 45), (255, 255, 255)

SCREENS = {
    # name: (width, height, avatar, language, caption)
    "kiosk": (900, 1600, "AV-01", "LUGANDA", "Oli otya? Nkuyambe ntya leero?"),
    "tablet": (1600, 1200, "AV-02", "ENGLISH", "Today: how plants make food from light."),
    "monitor": (1920, 1080, "AV-02", "SWAHILI", "Habari! Nikusaidie vipi leo?"),
    "phone": (900, 1950, "AV-01", "SWAHILI", "Karibu! Nikusaidie vipi leo?"),
}


def font(size):
    return ImageFont.truetype(FONT, size)


def wrap(draw, text, f, width):
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=f) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line]


def make(name, w, h, avatar, lang, caption):
    im = Image.new("RGB", (w, h), BLUE)
    portrait = Image.open(RENDERS / avatar / "portrait.png").convert("RGBA")
    portrait = portrait.crop(portrait.getchannel("A").getbbox())
    band_h = int(min(w, h) * 0.30)
    target_h = int((h - band_h) * 0.92)
    scale = target_h / portrait.height
    pw = int(portrait.width * scale)
    if pw > w * 1.1:
        scale = w * 1.1 / portrait.width
    portrait = portrait.resize((int(portrait.width * scale), int(portrait.height * scale)), Image.LANCZOS)
    im.paste(portrait, ((w - portrait.width) // 2, h - band_h - portrait.height), portrait)
    d = ImageDraw.Draw(im)
    unit = min(w, h) / 100
    # LIVE pill
    f = font(int(unit * 4.2))
    label = f"LIVE · {lang}"
    tw = d.textlength(label, font=f)
    x0, y0 = int(unit * 5), int(unit * 5)
    d.rounded_rectangle((x0, y0, x0 + tw + unit * 11, y0 + unit * 8.5), radius=int(unit * 4.25), fill=WHITE)
    d.ellipse((x0 + unit * 3, y0 + unit * 3, x0 + unit * 5.5, y0 + unit * 5.5), fill=RED)
    d.text((x0 + unit * 7.5, y0 + unit * 4.25), label, font=f, fill=BAND, anchor="lm")
    # caption band
    d.rectangle((0, h - band_h, w, h), fill=BAND)
    f = font(int(unit * 6.5))
    lines = wrap(d, caption, f, w - unit * 12)
    y = h - band_h + (band_h - len(lines) * unit * 8.5) / 2 + unit * 4
    for line in lines:
        d.text((unit * 6, y), line, font=f, fill=WHITE, anchor="lm")
        y += unit * 8.5
    OUT.mkdir(parents=True, exist_ok=True)
    im.save(OUT / f"{name}.png")
    print(name, im.size)


if __name__ == "__main__":
    for n, args in SCREENS.items():
        make(n, *args)
