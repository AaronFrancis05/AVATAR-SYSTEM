"""M2: listening clips MO-LIS-01 to 06, head and face only, layered on the idle loops (prompt M2).

    blender AV-01_Amara.blend --background --python scripts/blender/motion/make_listening.py -- --id AV-01
    ... -- --id AV-01 --render <dir>     # 12 s of MO-IDLE-01 with clips on top at seeded random times

Builds each clip from the open avatar's rig, measures it, and writes the actions alone to
assets/motion/master/listening.blend, and the clips' face curves to listening.face.json beside it
(the web export keeps bones only; the player reads the face curves from the JSON). The avatar
file is never saved.

A clip turns the neck and head (35% and 65% of each turn) and sets face keys; it starts and ends
at rest, so the player lays it on whichever idle loop runs as an additive clip. Motion is built
from eased bumps, not straight lines: a nod drops faster than it comes back and rebounds a little
past rest; repeated nods differ in size and timing; the eyes lead the head in the glance.
Rotations are in the avatar's axes (+x her left, -y forward, +z up): +X pitches the head forward
(a nod down), +Z turns her face to her left, +Y rolls her head toward her right shoulder.

The live player plays these at moments it detects (web/player/src/conversation.ts): mm-hm or a
nod when the caller pauses, a slow nod or the tilt while they talk on, the glance when the agent
starts thinking, the smile when it hands the turn back.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "avatars"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import make_idle  # noqa: E402
import rig_poses  # noqa: E402
from check_asset import action_curves  # noqa: E402

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
SHARE = {"neck_01": 0.35, "head": 0.65}
LIMITS = {"seconds": (1.0, 3.0), "rest_deg": 0.01, "rest_key": 1e-4, "end_speed_deg_s": 2.0,
          "linear_share": 0.15, "head_deg": 15.0}


def ease(s):
    """Smootherstep 0..1: zero speed and acceleration at both ends."""
    s = min(max(s, 0.0), 1.0)
    return s * s * s * (s * (6 * s - 15) + 10)


def bump(t, start, rise, hold, fall):
    """0 before start, up to 1 over `rise`, held, back to 0 over `fall`."""
    if t <= start or t >= start + rise + hold + fall:
        return 0.0
    if t < start + rise:
        return ease((t - start) / rise)
    if t < start + rise + hold:
        return 1.0
    return 1.0 - ease((t - start - rise - hold) / fall)


def nod(t, start, size, down, up, rebound=0.15):
    """A nod in degrees: down fast, back up slower, a little past rest, then settle."""
    settle = 0.6 * up
    if t <= start:
        return 0.0
    if t < start + down:
        return size * ease((t - start) / down)
    if t < start + down + up:
        return size * (1 + rebound) * (1 - ease((t - start - down) / up)) - size * rebound
    if t < start + down + up + settle:
        return -size * rebound * (1 - ease((t - start - down - up) / settle))
    return 0.0


# Each clip: seconds, and functions of t (seconds) giving head degrees (pitch, yaw, roll) and face keys.
def clip_01(t):  # two small nods, the second smaller and quicker
    return (nod(t, 0.05, 7.0, 0.17, 0.30) + nod(t, 0.58, 4.0, 0.14, 0.26), 0.0, 0.0), {}


def clip_02(t):  # one slow nod
    return (nod(t, 0.08, 9.0, 0.45, 0.75, rebound=0.08), 0.0, 0.0), {}


def clip_03(t):  # head tilt of 6 degrees with the brows raised; the brows lead
    tilt = 6.0 * bump(t, 0.10, 0.50, 1.00, 0.60)
    brows = bump(t, 0.05, 0.35, 1.15, 0.55)
    return (0.8 * bump(t, 0.10, 0.50, 1.00, 0.60), 0.0, tilt), {
        "browInnerUp": 0.40 * brows, "browOuterUpLeft": 0.30 * brows, "browOuterUpRight": 0.30 * brows}


def clip_04(t):  # "mm-hm": a nod and a smaller one, lips pressed, a slight smile that lingers
    press = bump(t, 0.02, 0.15, 0.55, 0.35)
    smile = bump(t, 0.15, 0.30, 0.55, 0.50)
    return (nod(t, 0.10, 6.0, 0.18, 0.30) + nod(t, 0.62, 3.0, 0.15, 0.25), 0.0, 0.0), {
        "mouthPressLeft": 0.35 * press, "mouthPressRight": 0.35 * press,
        "mouthSmileLeft": 0.25 * smile, "mouthSmileRight": 0.25 * smile}


def clip_05(t):  # thinking glance: eyes up and to her right first, the head follows, then back
    eyes = bump(t, 0.10, 0.12, 1.15, 0.22)
    head = bump(t, 0.20, 0.45, 0.75, 0.55)
    return (-3.0 * head, -5.0 * head, -1.0 * head), {
        "eyeLookUpLeft": 0.50 * eyes, "eyeLookUpRight": 0.50 * eyes,
        "eyeLookOutRight": 0.45 * eyes, "eyeLookInLeft": 0.45 * eyes,  # both eyes to her right
        "browInnerUp": 0.15 * head}


def clip_06(t):  # warm smile with a small nod and tilt
    smile = bump(t, 0.10, 0.40, 1.20, 0.80)
    return (nod(t, 0.25, 2.5, 0.30, 0.45, rebound=0.05), 0.0, 2.0 * bump(t, 0.15, 0.50, 1.00, 0.80)), {
        "mouthSmileLeft": 0.50 * smile, "mouthSmileRight": 0.50 * smile,
        "cheekSquintLeft": 0.45 * smile, "cheekSquintRight": 0.45 * smile,
        "eyeSquintLeft": 0.20 * smile, "eyeSquintRight": 0.20 * smile}


CLIPS = {
    1: ("nod", 1.4, clip_01), 2: ("slow nod", 1.8, clip_02), 3: ("tilt with brows raised", 2.4, clip_03),
    4: ("mm-hm", 1.6, clip_04), 5: ("thinking glance", 2.2, clip_05), 6: ("warm smile", 2.6, clip_06),
}


def clip_name(number):
    return f"MO-LIS-{number:02d}"


def turn(degrees):
    pitch, yaw, roll = (math.radians(a) for a in degrees)
    return Quaternion(Z, yaw) @ Quaternion(X, pitch) @ Quaternion(Y, roll)


def sample(number):
    """Head degrees and face weights per frame, frames 0..N."""
    _, seconds, fn = CLIPS[number]
    frames = round(seconds * cv.FPS)
    head, face = [], []
    for f in range(frames + 1):
        h, k = fn(f / cv.FPS)
        head.append(h)
        face.append(k)
    keys = sorted({k for row in face for k in row})
    return frames, head, {k: [row.get(k, 0.0) for row in face] for k in keys}


def pose_head(rig, degrees):
    """Neck and head from rest by the turn, shared 35/65, in the avatar's axes."""
    for name in SHARE:
        rig.pose.bones[name].matrix_basis.identity()
    bpy.context.view_layer.update()
    pitch, yaw, roll = degrees
    for name, share in SHARE.items():
        rig_poses.rotate(rig, name, turn((pitch * share, yaw * share, roll * share)))


def face_meshes(keys):
    return [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys
            and any(k in o.data.shape_keys.key_blocks for k in keys)]


def build(rig, number, frames, head, face):
    """Action MO-LIS-0n: neck and head (Euler, every frame) and face keys on every mesh with them."""
    name = clip_name(number)
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    data = rig.animation_data or rig.animation_data_create()
    data.action = action
    if hasattr(action, "slots"):
        data.action_slot = action.slots.new(id_type="OBJECT", name=rig.name)
    for bone in SHARE:
        rig.pose.bones[bone].rotation_mode = "XYZ"
    previous = {}
    for f in range(frames + 1):
        pose_head(rig, head[f])
        for bone in SHARE:
            pb = rig.pose.bones[bone]
            euler = pb.matrix_basis.to_quaternion().to_euler("XYZ", previous.get(bone, pb.rotation_euler))
            pb.rotation_euler = euler
            previous[bone] = euler.copy()
            pb.keyframe_insert("rotation_euler", frame=f + 1, group=bone)
    for obj in face_meshes(face):
        blocks = obj.data.shape_keys.key_blocks
        here = [k for k in face if k in blocks]
        keys_data = obj.data.shape_keys.animation_data or obj.data.shape_keys.animation_data_create()
        keys_data.action = action
        if hasattr(action, "slots"):
            keys_data.action_slot = action.slots.new(id_type="KEY", name=obj.name)
        for key in here:
            for f, value in enumerate(face[key]):
                blocks[key].value = value
                blocks[key].keyframe_insert("value", frame=f + 1)
            blocks[key].value = 0.0
        keys_data.action = None
    for curve in action_curves(action):
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"  # every frame is keyed from the eased curves
        curve.update()
    data.action = None
    for bone in SHARE:
        rig.pose.bones[bone].matrix_basis.identity()
    return action


def measure(rig, number, action, frames, head, face):
    """Read the evaluated rig back and check M2's limits, including STOP IF mechanical."""
    label, seconds, _ = CLIPS[number]
    data = rig.animation_data
    data.action = action
    if hasattr(action, "slots"):
        data.action_slot = next(s for s in action.slots if s.target_id_type == "OBJECT")
    scene = bpy.context.scene
    angles, moved = [], set()
    rest = {b: rig.pose.bones[b].bone.matrix_local.to_quaternion() for b in SHARE}
    for f in range(frames + 1):
        scene.frame_set(f + 1)
        q = rig.pose.bones["head"].matrix.to_quaternion() @ rest["head"].inverted()
        angles.append(math.degrees(q.angle))
        for bone in rig.pose.bones:
            if bone.name not in SHARE and bone.matrix_basis.to_quaternion().angle > 1e-6:
                moved.add(bone.name)
    data.action = None
    speeds = [abs(b - a) * cv.FPS for a, b in zip(angles, angles[1:])]
    accel = [abs(c - 2 * b + a) * cv.FPS * cv.FPS for a, b, c in zip(angles, angles[1:], angles[2:])]
    moving = [i for i, s in enumerate(speeds[1:]) if s > 1.0]
    linear = sum(1 for i in moving if accel[i] < 2.0) / max(len(moving), 1)
    face_peak = {k: round(max(v), 3) for k, v in face.items()}
    face_ends = max([abs(v[0]) for v in face.values()] + [abs(v[-1]) for v in face.values()] + [0.0])
    result = {
        "what": label, "seconds": round(frames / cv.FPS, 3), "frames": frames + 1,
        "head_peak_deg": round(max(angles), 2), "start_deg": round(angles[0], 4), "end_deg": round(angles[-1], 4),
        "start_speed_deg_s": round(speeds[0], 3), "end_speed_deg_s": round(speeds[-1], 3),
        "linear_share_while_moving": round(linear, 3), "face_peaks": face_peak, "face_at_ends": round(face_ends, 5),
        "other_bones_moved": sorted(moved), "channels": len(action_curves(action)),
    }
    lo, hi = LIMITS["seconds"]
    result["failures"] = [text for bad, text in (
        (not lo <= seconds <= hi, "outside 1 to 3 s"),
        (max(angles[0], angles[-1]) > LIMITS["rest_deg"] or face_ends > LIMITS["rest_key"], "does not start and end at rest"),
        (max(speeds[0], speeds[-1]) > LIMITS["end_speed_deg_s"], "does not ease in and out"),
        (linear > LIMITS["linear_share"], "moves at constant speed too much of the time (mechanical)"),
        (max(angles) > LIMITS["head_deg"], "turns the head more than 15 degrees"),
        (bool(moved), "moves bones other than the neck and head"),
    ) if bad]
    return result


def face_json(samples):
    """The clips' face curves for the web player: per clip, frames per second and one list per key."""
    return {"fps": cv.FPS, "source": "scripts/blender/motion/make_listening.py",
            "clips": {clip_name(n): {k: [round(v, 4) for v in vals] for k, vals in face.items()}
                      for n, (_, _, face) in samples.items()}}


def render(rig, samples, folder, seconds=12, seed=7):
    """Prompt M2 VERIFY: MO-IDLE-01 with listening clips on top at seeded random times, 12 s."""
    folder.mkdir(parents=True, exist_ok=True)
    idle_path = cv.repo_root() / "assets" / "motion" / "master" / "idle.blend"
    with bpy.data.libraries.load(str(idle_path)) as (src, dst):
        dst.actions = ["MO-IDLE-01"]
    idle = bpy.data.actions["MO-IDLE-01"]
    rng = random.Random(seed)
    order = list(samples)
    rng.shuffle(order)
    plan, at = [], rng.uniform(0.4, 1.0)
    for number in order:
        frames = samples[number][0]
        if at + frames / cv.FPS > seconds - 0.3:
            break
        plan.append((round(at * cv.FPS), number))
        at += frames / cv.FPS + rng.uniform(0.3, 1.2)
    total = seconds * cv.FPS
    scene = bpy.context.scene
    make_idle.assign(rig, idle)
    names = [b.name for b in rig.pose.bones]
    baked = []
    keys = sorted({k for _, _, face in samples.values() for k in face})
    for f in range(total):
        scene.frame_set(f % int(idle.frame_range[1] - 1) + 1)
        head, face = (0.0, 0.0, 0.0), {}
        for start, number in plan:
            frames, head_track, face_track = samples[number]
            if start <= f <= start + frames:
                head = head_track[f - start]
                face = {k: v[f - start] for k, v in face_track.items()}
        pose = {n: rig.pose.bones[n].matrix_basis.copy() for n in names}
        for name, share in SHARE.items():
            rig_poses.rotate(rig, name, turn(tuple(a * share for a in head)))
        baked.append(({n: rig.pose.bones[n].matrix_basis.copy() for n in names}, face))
        for n, m in pose.items():
            rig.pose.bones[n].matrix_basis = m
    rig.animation_data.action = None
    sequence = bpy.data.actions.new("MO-LIS-SEQUENCE")
    data = rig.animation_data
    data.action = sequence
    if hasattr(sequence, "slots"):
        data.action_slot = sequence.slots.new(id_type="OBJECT", name=rig.name)
    for n in names:
        rig.pose.bones[n].rotation_mode = "QUATERNION"
    for f, (pose, _) in enumerate(baked):
        for n, m in pose.items():
            pb = rig.pose.bones[n]
            pb.matrix_basis = m
            pb.keyframe_insert("rotation_quaternion", frame=f + 1, group=n)
            pb.keyframe_insert("location", frame=f + 1, group=n)
    for obj in face_meshes(keys):
        blocks = obj.data.shape_keys.key_blocks
        kd = obj.data.shape_keys.animation_data or obj.data.shape_keys.animation_data_create()
        kd.action = sequence
        if hasattr(sequence, "slots"):
            kd.action_slot = sequence.slots.new(id_type="KEY", name=obj.name)
        for key in [k for k in keys if k in blocks]:
            for f, (_, face) in enumerate(baked):
                blocks[key].value = face.get(key, 0.0)
                blocks[key].keyframe_insert("value", frame=f + 1)
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            obj.hide_viewport = False
    scene, camera = make_idle.stage()
    scene.eevee.taa_render_samples = 16
    scene.render.resolution_x, scene.render.resolution_y = 540, 720
    head_at = rig.matrix_world @ rig.pose.bones["head"].head
    target = head_at + Vector((0.0, -0.03, 0.0))  # head and shoulders, the face in the upper half
    camera.data.lens = 85
    camera.location = target + Vector((0.30, -1.30, 0.04))
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.frame_start, scene.frame_end = 1, total
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.filepath = str(folder / "MO-LIS_sequence.mp4")
    bpy.ops.render.render(animation=True)
    return [{"frame": s + 1, "second": round(s / cv.FPS, 2), "clip": clip_name(n)} for s, n in plan]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="the avatar whose rig the clips are built on")
    parser.add_argument("--render", help="folder for the 12 s sequence video")
    parser.add_argument("--out", help="where to write the actions (default assets/motion/master/listening.blend)")
    args = parser.parse_args(argv)
    cv.require_spec(args.id)
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        sys.exit("no armature in the open file")
    if bpy.context.scene.render.fps != cv.FPS:
        sys.exit(f"scene is {bpy.context.scene.render.fps} fps, clips are {cv.FPS}")
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            obj.hide_viewport = True
    if rig.animation_data:
        rig.animation_data.action = None
    rig_poses.reset(rig)
    report, built, samples = {"rig": rig.name, "clips": {}}, [], {}
    for number in sorted(CLIPS):
        frames, head, face = sample(number)
        samples[number] = (frames, head, face)
        action = build(rig, number, frames, head, face)
        report["clips"][action.name] = measure(rig, number, action, frames, head, face)
        built.append(action)
    failed = {n: r["failures"] for n, r in report["clips"].items() if r["failures"]}
    if not failed:
        out = Path(args.out) if args.out else cv.repo_root() / "assets" / "motion" / "master" / "listening.blend"
        out.parent.mkdir(parents=True, exist_ok=True)
        bpy.data.libraries.write(str(out), set(built), fake_user=True, compress=True)
        face_path = out.with_name("listening.face.json")
        face_path.write_text(json.dumps(face_json(samples), separators=(",", ":")), encoding="utf-8")
        report["written"] = [str(out), str(face_path)]
    print("LISTENING " + json.dumps(report), flush=True)
    if failed:
        sys.exit(f"listening clips failed their limits, nothing written: {failed}")
    if args.render:
        print("SEQUENCE " + json.dumps(render(rig, samples, Path(args.render))), flush=True)


if __name__ == "__main__":
    main()
