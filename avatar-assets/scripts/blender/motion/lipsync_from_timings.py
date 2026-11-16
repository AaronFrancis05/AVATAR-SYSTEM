"""M5: the lip-sync test clip, rendered close up with its audio (prompt M5).

    # English, exact phoneme timings from Windows' voice (scripts/voice/sapi_timings.ps1):
    blender AV-01_Amara.blend --background --python scripts/blender/motion/lipsync_from_timings.py -- \
        --id AV-01 --language en --audio en.wav --timings en.timings.json
    # Luganda or Swahili, text spread over the audio (no timings from the voice):
    ... -- --id AV-01 --language lg --audio lg.wav --text "..."

Keys the 15 viseme shape keys on every mesh that has them from scripts/blender/lib/lipsync.py
(lookup table specs/phonemes.yaml; neighbours cross-fade over about 2.4 frames; the two weights
of a cross-fade add to 1, so the jaw never closes between vowels), adds blinks, plays MO-IDLE-01
on the body so the head is not frozen, and renders CAM_close with the audio to
renders/lipsync_test_<ID>_<language>.mp4. Writes the runtime viseme timeline beside it, the form
the player receives. Subdivision is off, as in the web export. The avatar file is never saved.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import conventions as cv  # noqa: E402
import lipsync as ls  # noqa: E402

TAIL_FRAMES = 12  # rest after the speech, so the clip does not end on an open mouth
BLINK = (2, 3)    # frames to close and to open, as in MO-IDLE
CLOSE = {"location": (0.0, -0.80, 1.60), "target": (0.0, -0.08, 1.585), "lens": 60}


def segments_for(args, table, samples, rate):
    start, end = ls.voiced_span(samples, rate)
    if args.timings:
        timings = json.loads(Path(args.timings).read_text(encoding="utf-8-sig"))
        return ls.from_sapi(timings, table), {"method": "phoneme timings", "source": timings.get("source"),
                                               "text": timings.get("text")}
    chunks = ls.voiced_chunks(samples, rate)
    phrases = len(ls.phrases(ls.text_units(args.text, table)))
    segments = ls.from_text(args.text, table, start, end, chunks)
    return segments, {"method": "text spread", "text": args.text, "voiced_ms": [start, end],
                      "phrases": phrases, "audio_chunks": len(chunks),
                      "per_phrase": len(chunks) > 1 and phrases > 1}


def key_visemes(segments, frames, table, loudness, natural=True):
    """One action per mesh with any viseme (teeth and tongue carry some only), keyed every frame.
    `natural`: lipsync.articulate (coarticulation, loudness, peaks) then smoothing; otherwise every
    sound at full shape. Returns the meshes, per sound the highest weight it reaches on a rendered
    frame, and how jittery the result is."""
    names = [v for v in cv.VISEMES_15 if v != "sil"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys
              and any(v in o.data.shape_keys.key_blocks for v in names)]
    for obj in meshes:
        keys = obj.data.shape_keys
        data = keys.animation_data or keys.animation_data_create()
        data.action = bpy.data.actions.new(f"MO-LIPSYNC-{obj.name}")
        # Visemes only: the other keys hold the face's and body's fixed shaping (MPFB, outfit fit).
        # Zeroing them all once put the face back to MakeHuman's base, away from the eyes and hair.
        for name in names:
            if name in keys.key_blocks:
                keys.key_blocks[name].value = 0.0
    step = 1000.0 / cv.FPS
    times = [(frame - 1) * step for frame in range(1, frames + 1)]
    if natural:
        raw = [ls.articulate(segments, t, table, loudness) for t in times]
    else:
        raw = [ls.weights(segments, t) for t in times]
    tracks = {name: [w.get(name, 0.0) for w in raw] for name in names}
    if natural:
        tracks = ls.smooth_tracks(tracks, step)
        # Lips must meet on p, b and m: the frame nearest each one's middle closes fully, even when
        # the sound falls between two frames (a Luganda "mb" peaked at 0.79 on its frames).
        for start, end, viseme in segments:
            if viseme == "PP":
                k = min(len(times) - 1, round((start + end) / 2 / step))
                tracks["PP"][k] = max(tracks["PP"][k], table["peak"].get("PP", 1.0))
    reached = [0.0] * len(segments)
    for i, (start, end, viseme) in enumerate(segments):
        if viseme == "sil":
            continue
        frames_in = [k for k, t in enumerate(times) if start - ls.RAMP_MS / 2 <= t <= end + ls.RAMP_MS / 2]
        reached[i] = max((tracks[viseme][k] for k in frames_in), default=0.0)
    for k, frame in enumerate(range(1, frames + 1)):
        for obj in meshes:
            for name in names:
                block = obj.data.shape_keys.key_blocks.get(name)
                if block is not None:
                    block.value = tracks[name][k]
                    block.keyframe_insert("value", frame=frame)
    peaks = [(round(s), v, round(r, 2)) for (s, _, v), r in zip(segments, reached) if v != "sil"]
    turns = sum(1 for values in tracks.values() for a, b, c in zip(values, values[1:], values[2:])
                if (b - a) * (c - b) < 0 and abs(b - a) + abs(c - b) > 0.05)
    lips = [p[2] for p in peaks if p[1] == "PP"]
    jaw = [sum(tracks[n][k] for n in ls.OPEN) for k in range(len(times))]
    return meshes, peaks, {"direction_changes_per_second": round(turns / (len(times) / cv.FPS), 1),
                           "lip_closures_lowest": min(lips) if lips else None,
                           "open_shape_mean": round(sum(jaw) / len(jaw), 3)}


def key_blinks(meshes, frames, seed):
    """Blinks 2 to 6 s apart, the first within the first 1.5 s."""
    rng = random.Random(seed)
    at, starts = rng.uniform(0.6, 1.5), []
    while at * cv.FPS + sum(BLINK) < frames:
        starts.append(round(at * cv.FPS) + 1)
        at += rng.uniform(2.0, 6.0)
    for obj in meshes:
        for name in ("eyeBlinkLeft", "eyeBlinkRight"):
            if name not in obj.data.shape_keys.key_blocks:
                continue
            block = obj.data.shape_keys.key_blocks[name]
            for start in starts:
                for frame, value in ((start, 0.0), (start + BLINK[0], 1.0), (start + sum(BLINK), 0.0)):
                    block.value = value
                    block.keyframe_insert("value", frame=frame)
            block.value = 0.0
    blink_only = [o for o in bpy.data.objects if o.type == "MESH" and o not in meshes and o.data.shape_keys
                  and "eyeBlinkLeft" in o.data.shape_keys.key_blocks]
    for obj in blink_only:  # brows and lashes follow the lids
        keys = obj.data.shape_keys
        data = keys.animation_data or keys.animation_data_create()
        data.action = bpy.data.actions.new(f"MO-LIPSYNC-{obj.name}")
        for name in ("eyeBlinkLeft", "eyeBlinkRight"):
            block = keys.key_blocks[name]
            for start in starts:
                for frame, value in ((start, 0.0), (start + BLINK[0], 1.0), (start + sum(BLINK), 0.0)):
                    block.value = value
                    block.keyframe_insert("value", frame=frame)
            block.value = 0.0
    return starts


def play_idle(rig, name="MO-IDLE-01"):
    """The body breathes and the head drifts under the speech, as in the player."""
    path = cv.repo_root() / "assets" / "motion" / "master" / "idle.blend"
    if not path.exists():
        return None
    with bpy.data.libraries.load(str(path)) as (source, target):
        target.actions = [name] if name in source.actions else []
    action = bpy.data.actions.get(name)
    if action is None:
        return None
    data = rig.animation_data or rig.animation_data_create()
    data.action = action
    if hasattr(data, "action_slot"):
        data.action_slot = next(s for s in action.slots if s.target_id_type == "OBJECT")
    return name


def stage(frames, audio, out):
    scene = bpy.context.scene
    for obj in [o for o in bpy.data.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj)
    camera = bpy.data.objects.new("CAM_close", bpy.data.cameras.new("CAM_close"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = CLOSE["lens"]
    camera.location = Vector(CLOSE["location"])
    camera.rotation_euler = (Vector(CLOSE["target"]) - camera.location).to_track_quat("-Z", "Y").to_euler()
    for name, energy, angles in (("key", 3.0, (55, 0, -35)), ("fill", 1.2, (65, 0, 45)), ("rim", 1.5, (120, 0, 180))):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        light.data.energy = energy
        light.rotation_euler = [math.radians(a) for a in angles]
        scene.collection.objects.link(light)
    world = bpy.data.worlds.new("lipsync")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.62, 0.64, 0.68, 1)
    scene.world = world
    for obj in bpy.data.objects:
        for modifier in obj.modifiers:
            if modifier.type == "SUBSURF":
                modifier.show_render = False  # as shipped to the web
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16
    scene.render.resolution_x, scene.render.resolution_y = cv.ASPECTS["1x1"]
    scene.render.resolution_percentage = 100
    scene.render.fps = cv.FPS
    scene.frame_start, scene.frame_end = 1, frames
    editor = scene.sequence_editor_create()
    strips = editor.strips if hasattr(editor, "strips") else editor.sequences
    strips.new_sound("speech", str(audio), 1, 1)
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.audio_codec = "AAC"
    scene.render.ffmpeg.audio_bitrate = 128
    scene.render.filepath = str(out)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True)
    parser.add_argument("--language", required=True, help="en, lg (Luganda) or sw (Swahili); names the output")
    parser.add_argument("--audio", required=True, help="16-bit PCM WAV of the sentence")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--timings", help="phoneme timings JSON from scripts/voice/sapi_timings.ps1")
    source.add_argument("--text", help="the sentence, spread over the audio")
    parser.add_argument("--no-render", action="store_true", help="key and report only")
    parser.add_argument("--plain", action="store_true", help="every sound at full shape, no coarticulation (to compare)")
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args(argv)
    cv.require_spec(args.id)
    audio = Path(args.audio).resolve()
    samples, rate = ls.read_wav(audio)
    length_ms = len(samples) * 1000.0 / rate
    table = ls.load_table()
    segments, how = segments_for(args, table, samples, rate)
    frames = math.ceil(length_ms / 1000.0 * cv.FPS) + TAIL_FRAMES
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    if rig.animation_data:
        rig.animation_data.action = None
    meshes, peaks, motion = key_visemes(segments, frames, table, ls.loudness_curve(samples, rate), not args.plain)
    blinks = key_blinks(meshes, frames, args.seed)
    idle = play_idle(rig)
    folder = cv.repo_root() / "renders"
    out = folder / f"lipsync_test_{args.id}_{args.language}.mp4"
    timeline = {"avatar": args.id, "language": args.language, "audio_ms": round(length_ms), **how,
                "visemes": ls.timeline(segments)}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"lipsync_test_{args.id}_{args.language}.visemes.json").write_text(json.dumps(timeline, indent=1), encoding="utf-8")
    short = [(round(s), v, round(e - s)) for s, e, v in segments if v != "sil" and e - s < 1000.0 / cv.FPS]
    report = {"language": args.language, **how, "natural": not args.plain, **motion, "audio_ms": round(length_ms), "frames": frames,
              "segments": len(segments), "meshes_keyed": [o.name for o in meshes], "blink_frames": blinks,
              "idle": idle, "visemes_used": sorted({v for _, v, _ in peaks}),
              "weakest_sound_on_a_frame": min(peaks, key=lambda p: p[2]) if peaks else None,
              "sounds_under_half_weight": [p for p in peaks if p[2] < 0.5],
              "sounds_shorter_than_a_frame": len(short), "video": str(out)}
    print(json.dumps(report, indent=2), flush=True)
    if not args.no_render:
        stage(frames, audio, out)
        bpy.ops.render.render(animation=True)
        print("WROTE", out, flush=True)


if __name__ == "__main__":
    main()
