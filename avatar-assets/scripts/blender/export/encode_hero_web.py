"""Encode the hero renders (render_hero_scene.py) for the website.

    uv run --no-project --with pillow python scripts/blender/export/encode_hero_web.py \
        --loop renders/marketing/AV-01/hero --push renders/marketing/AV-01/hero-push --out renders/marketing/AV-01/web/hero

Writes, into --out:
    hero-loop.webm          the 9 s loop, VP9, 1600 x 900, no audio (autoplay muted)
    hero-loop.mp4           the same, H.264 (Safari), faststart
    hero-poster.webp        loop frame 1 (poster and reduced-motion still)
    hero-poster-mobile.webp loop frame 1 cropped 4:5 on the avatar
    intro.webm / intro.mp4  push frames 1-45: the load intro, plays once
    scroll/0001.webp ...    push frames 46-90 for the canvas scroll scrub, 1280 x 720
    encode.json             sizes in bytes and the seam check

Seam check: the last push intro frame must equal loop frame 1 (render_hero_scene.py meets them by
design); the mean absolute difference is reported and the script fails above 1.0.
Needs ffmpeg on PATH.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

FPS = 30


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def video(frames, pattern_start, count, out_stem):
    common = ["-framerate", str(FPS), "-start_number", str(pattern_start), "-i", str(frames / "%04d.png")]
    if count:
        common += ["-frames:v", str(count)]
    ffmpeg(*common, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "36", "-row-mt", "1", "-pix_fmt", "yuv420p",
           "-an", str(out_stem.with_suffix(".webm")))
    ffmpeg(*common, "-c:v", "libx264", "-crf", "24", "-preset", "slow", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", "-an", str(out_stem.with_suffix(".mp4")))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--loop", required=True, type=Path)
    p.add_argument("--push", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    out = a.out
    (out / "scroll").mkdir(parents=True, exist_ok=True)
    loop_frames = sorted((a.loop / "frames").glob("*.png"))
    push_frames = sorted((a.push / "frames").glob("*.png"))
    if not loop_frames or len(push_frames) < 2:
        sys.exit(f"missing frames: loop {len(loop_frames)}, push {len(push_frames)}")
    half = len(push_frames) // 2

    first = Image.open(loop_frames[0]).convert("RGB")
    meet = Image.open(push_frames[half]).convert("RGB")
    seam = sum(ImageStat.Stat(ImageChops.difference(first, meet)).mean) / 3
    report = {"loop_frames": len(loop_frames), "push_frames": len(push_frames), "seam_mean_diff": round(seam, 3)}
    if seam > 1.0:
        sys.exit(f"push frame {half + 1} does not match loop frame 1: mean difference {seam:.2f}")

    video(a.loop / "frames", int(loop_frames[0].stem), 0, out / "hero-loop")
    video(a.push / "frames", 1, half, out / "intro")
    first.save(out / "hero-poster.webp", quality=82)
    w, h = first.size
    cx = int(w * 0.6)  # the avatar stands right of centre (SHIFT_X in render_hero_scene.py)
    cw = int(h * 4 / 5)
    first.crop((max(0, cx - cw // 2), 0, min(w, cx + cw // 2), h)).save(out / "hero-poster-mobile.webp", quality=82)
    for i, f in enumerate(push_frames[half:], start=1):
        Image.open(f).convert("RGB").resize((1280, 720), Image.LANCZOS).save(out / "scroll" / f"{i:04d}.webp", quality=72)

    sizes = {f.relative_to(out).as_posix(): f.stat().st_size for f in sorted(out.rglob("*")) if f.is_file()}
    report["bytes"] = {k: v for k, v in sizes.items() if not k.startswith("scroll/")}
    report["scroll_frames"] = sum(1 for k in sizes if k.startswith("scroll/"))
    report["scroll_bytes"] = sum(v for k, v in sizes.items() if k.startswith("scroll/"))
    (out / "encode.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
