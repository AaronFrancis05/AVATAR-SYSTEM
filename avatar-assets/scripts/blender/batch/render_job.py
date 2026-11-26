"""B5: render one batch video job headless (FR-VID-01, FR-VID-03).

    blender AV-01_Amara.blend --background --python scripts/blender/batch/render_job.py -- --job job.json

job.json: {"avatar": "AV-01", "language": "en|lg|sw", "audio": "<16-bit PCM WAV>",
           "text": "<the script>", "out": "<folder>"}

Writes into "out":
    video.mp4      the avatar speaking the audio, H.264 and AAC, 720 x 720, 30 fps
    captions.vtt   WebVTT captions spread over the voiced audio (lib/captions.py)
    render.json    what was rendered and seconds per stage

The motion is the same as the M5 lip-sync clip (motion/lipsync_from_timings.py): the 15 visemes
keyed from the text spread over the audio (the voices give no timings), blinks, and MO-IDLE-01 on
the body, never new motion. The avatar file is never saved. Captions are a separate file; the
worker adds them to the MP4 as a subtitle track and signs it with C2PA.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(0, str(HERE / "motion"))
import captions as cc  # noqa: E402
import conventions as cv  # noqa: E402
import lipsync as ls  # noqa: E402
import lipsync_from_timings as clip  # noqa: E402

LANGUAGES = {"en", "lg", "sw"}


def relink_textures():
    """Point images that do not resolve at the textures folder beside the .blend, in memory only:
    a .blend saved before save_blend_safely holds absolute Windows paths (as blender_app.py's
    REMAP_IMAGES_PY). Fails if a texture is still missing, so a video never renders untextured."""
    import ntpath
    import os

    folder = Path(bpy.data.filepath).parent / "textures"
    missing = []
    for image in bpy.data.images:
        if image.source != "FILE" or image.packed_file or os.path.exists(bpy.path.abspath(image.filepath)):
            continue
        target = folder / ntpath.basename(image.filepath)
        if target.exists():
            image.filepath = str(target)
            image.reload()
        else:
            missing.append(image.name)
    if missing:
        raise SystemExit("textures missing: " + ", ".join(missing))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    args = parser.parse_args(argv)
    job = json.loads(Path(args.job).read_text(encoding="utf-8"))
    if job["language"] not in LANGUAGES:
        raise SystemExit(f"language {job['language']!r} is not one of {sorted(LANGUAGES)}")
    cv.require_spec(job["avatar"])
    relink_textures()
    out = Path(job["out"])
    out.mkdir(parents=True, exist_ok=True)
    timing = {}
    began = time.perf_counter()

    audio = Path(job["audio"]).resolve()
    samples, rate = ls.read_wav(audio)
    length_ms = len(samples) * 1000.0 / rate
    table = ls.load_table()
    start, end = ls.voiced_span(samples, rate)
    segments = ls.from_text(job["text"], table, start, end, ls.voiced_chunks(samples, rate))
    frames = math.ceil(length_ms / 1000.0 * cv.FPS) + clip.TAIL_FRAMES

    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    if rig.animation_data:
        rig.animation_data.action = None
    meshes, _, motion = clip.key_visemes(segments, frames, table, ls.loudness_curve(samples, rate))
    clip.key_blinks(meshes, frames, seed=5)
    idle = clip.play_idle(rig)
    timing["keying_s"] = round(time.perf_counter() - began, 1)

    cues = cc.timed(job["text"], start, end)
    (out / "captions.vtt").write_text(cc.webvtt(cues), encoding="utf-8")

    video = out / "video.mp4"
    clip.stage(frames, audio, video)
    rendered = time.perf_counter()
    bpy.ops.render.render(animation=True)
    timing["render_s"] = round(time.perf_counter() - rendered, 1)

    report = {"avatar": job["avatar"], "language": job["language"], "audio_ms": round(length_ms),
              "voiced_ms": [round(start), round(end)], "frames": frames, "fps": cv.FPS,
              "size": list(cv.ASPECTS["1x1"]), "segments": len(segments), "captions": len(cues),
              "idle": idle, **motion, **timing,
              "seconds_per_frame": round(timing["render_s"] / frames, 3)}
    (out / "render.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report), flush=True)
    print("WROTE", video, flush=True)


if __name__ == "__main__":
    main()
