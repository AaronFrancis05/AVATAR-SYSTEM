"""M3: five placeholder co-speech gestures MO-GES-01 to 05 on the shared rig (prompt M3).

    blender AV-01_Amara.blend --background --python scripts/blender/motion/make_gestures.py -- --id AV-01
    ... -- --id AV-01 --render <dir>     # key-pose stills and all five in sequence (run on Modal)

Builds each gesture from the open avatar's rig, measures it, and writes the actions alone to
assets/motion/master/gestures.blend. The avatar file is never saved from here.

Every gesture starts and ends in the idle loops' hanging-arm pose (make_idle.ARMS), which the idle
loops hold still on every frame, so the player can lay a gesture on top of any idle loop as an
additive clip and it blends in and out with no cross-fade. Only arm and hand bones are keyed, plus
the neck and head for the glance that goes with indicating.

A gesture is a few key poses for the wrist (as rig_poses authors poses: a wrist target from the
shoulder, an elbow pole, finger and palm directions, a hand shape), solved on every frame. Between
keys the wrist travels a curve that bulges up and forward, not a straight line, and an eased
envelope takes the arm from the idle pose into the gesture and back (preparation, stroke, hold,
retraction). The hand trails the upper arm by LAG frames and the fingers one more (prompt M3: the
wrist trails the elbow by 2 to 3 frames).

Pointing: an index-finger point at someone is impolite in many places, including Uganda, where the
pilot runs. MO-GES-02 and 03 ("point right" and "point left") indicate with an open hand, palm up,
fingers together, the usual polite form. Flagged for review (prompt M3 STOP IF), not decided here.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "avatars"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import make_idle  # noqa: E402
import rig_poses  # noqa: E402
from check_asset import action_curves  # noqa: E402

# Two hand shapes the rig test does not have (degrees, as rig_poses.HAND_SHAPES).
SHAPES = {
    # Fingers straight and together, thumb along the side of the hand: open-hand indicating.
    "indicate": {"index": (3, 4, 3, -4), "middle": (3, 5, 3, 0), "ring": (4, 6, 4, 4), "pinky": (5, 7, 4, 8),
                 "thumb": (8, 5, 5)},
    # Between relaxed and open: a hand that talks without spelling anything.
    "loose": {"index": (6, 9, 6, 4), "middle": (7, 11, 6, 0), "ring": (9, 13, 7, -4), "pinky": (11, 15, 8, -8),
              "thumb": (-8, 5, 5)},
}
for _name, _shape in SHAPES.items():
    rig_poses.HAND_SHAPES.setdefault(_name, _shape)

LAG = {"upperarm": 0, "lowerarm": 1, "hand": 2, "fingers": 3}  # frames behind the solved pose
SETTLE = 0.2          # seconds of idle pose at the end, so the most-lagged bone is home by the last frame
ARC = 0.15            # bulge of the wrist's path between keys, as a share of the distance travelled
LIMITS = {"seconds": (1.0, 4.0), "arm_gap_mm": 15.0, "hands_apart_mm": 30.0, "wrist_speed_m_s": 2.5,
          "seam_deg": 0.01}

# Directions and wrist offsets (metres from the shoulder) in left-side coordinates: +x out to the
# side, -y forward, +z up. "r" and "both" mirror them (rig_poses). AV-01's shoulder sits at
# (0.163, -0.028, 1.33) and the arm reaches 0.465 m; every wrist target stays inside 0.45.
# A key is (seconds, wrist, elbow pole, finger direction, palm direction).
GESTURES = {
    1: {"what": "open palms: both hands forward, palms up, a small move outward",
        "side": "both", "shape": "open", "seconds": 2.4, "up_by": 0.55, "down_from": 1.6,
        "keys": [(0.55, (0.07, -0.29, -0.31), (0.45, 0.3, -1.0), (0.25, -1.0, 0.05), (0.0, 0.0, 1.0)),
                 (1.05, (0.15, -0.27, -0.28), (0.55, 0.3, -1.0), (0.5, -1.0, 0.1), (0.1, 0.0, 1.0))]},
    2: {"what": "point right: the right hand indicates to her right, open, palm up",
        "side": "r", "shape": "indicate", "seconds": 2.6, "up_by": 0.5, "down_from": 1.75,
        "keys": [(0.5, (0.27, -0.27, -0.15), (0.3, 0.4, -1.0), (0.7, -0.65, 0.05), (0.0, -0.3, 1.0)),
                 (0.8, (0.29, -0.30, -0.13), (0.3, 0.4, -1.0), (0.75, -0.62, 0.08), (0.0, -0.3, 1.0))],
        "glance": {"degrees": 14.0, "up_from": 0.15, "up_by": 0.5, "down_from": 1.35, "down_by": 1.9}},
    3: {"what": "point left: the left hand indicates to her left, open, palm up",
        "side": "l", "shape": "indicate", "seconds": 2.6, "up_by": 0.5, "down_from": 1.75,
        "keys": [(0.5, (0.27, -0.27, -0.15), (0.3, 0.4, -1.0), (0.7, -0.65, 0.05), (0.0, -0.3, 1.0)),
                 (0.8, (0.29, -0.30, -0.13), (0.3, 0.4, -1.0), (0.75, -0.62, 0.08), (0.0, -0.3, 1.0))],
        "glance": {"degrees": 14.0, "up_from": 0.15, "up_by": 0.5, "down_from": 1.35, "down_by": 1.9}},
    4: {"what": "explain: the right hand circles forward twice in front of the body",
        "side": "r", "shape": "loose", "seconds": 3.2, "up_by": 0.5, "down_from": 2.3,
        "circle": {"from": 0.5, "to": 2.1, "turns": 2, "centre": (0.09, -0.30, -0.25), "radius": 0.045,
                   "pole": (0.45, 0.3, -1.0), "finger": (-0.15, -1.0, 0.25), "palm": (-0.6, -0.1, 0.8)}},
    5: {"what": "welcome: the right arm opens out to the side, palm up",
        "side": "r", "shape": "open", "seconds": 2.8, "up_by": 0.45, "down_from": 1.9,
        "keys": [(0.45, (0.07, -0.28, -0.30), (0.45, 0.3, -1.0), (0.3, -1.0, 0.2), (0.0, -0.2, 1.0)),
                 (1.05, (0.32, -0.19, -0.21), (0.6, 0.4, -1.0), (0.85, -0.45, 0.25), (0.05, -0.45, 0.9))]},
}

FINGER_WORDS = ("thumb", *rig_poses.FINGERS)


def clip_name(number):
    return f"MO-GES-{number:02d}-placeholder"


def smooth(a, b, t):
    """0 before a, 1 after b, smootherstep between (zero speed and acceleration at both ends)."""
    if t <= a:
        return 0.0
    if t >= b:
        return 1.0
    s = (t - a) / (b - a)
    return s * s * s * (s * (6 * s - 15) + 10)


def envelope(t, up_from, up_by, down_from, down_by):
    return smooth(up_from, up_by, t) * (1 - smooth(down_from, down_by, t))


def circle_keys(c):
    """The explain gesture's wrist path as keys: a vertical circle, the top moving forward."""
    keys, steps = [], 12 * c["turns"]
    for i in range(steps + 1):
        angle = 2 * math.pi * c["turns"] * i / steps
        wrist = Vector(c["centre"]) + c["radius"] * Vector((0.0, -math.sin(angle), math.cos(angle) - 1.0))
        keys.append((c["from"] + (c["to"] - c["from"]) * i / steps, tuple(wrist), c["pole"], c["finger"], c["palm"]))
    return keys


def keys_of(gesture):
    return circle_keys(gesture["circle"]) if "circle" in gesture else gesture["keys"]


def target_at(gesture, t):
    """Wrist offset, pole, finger and palm directions at time t, curving between keys."""
    keys = keys_of(gesture)
    if t <= keys[0][0]:
        return keys[0][1:]
    if t >= keys[-1][0]:
        return keys[-1][1:]
    for (t0, *a), (t1, *b) in zip(keys, keys[1:]):
        if t0 <= t <= t1:
            break
    s = smooth(0.0, 1.0, (t - t0) / (t1 - t0)) if "circle" not in gesture else (t - t0) / (t1 - t0)
    w0, w1 = Vector(a[0]), Vector(b[0])
    bulge = ARC * (w1 - w0).length * Vector((0.0, -0.3, 1.0)).normalized()
    wrist = w0.lerp(w1, s) + 4 * s * (1 - s) * (bulge if "circle" not in gesture else Vector())
    mix = [Vector(x).lerp(Vector(y), s) for x, y in zip(a[1:], b[1:])]
    return (tuple(wrist), *(tuple(v) for v in mix))


def sides(gesture):
    return ("l", "r") if gesture["side"] == "both" else (gesture["side"],)


def arm_bones(side):
    return [f"{b}_{side}" for b in ("upperarm", "lowerarm", "hand")] + \
        [f"{f}_0{i}_{side}" for f in FINGER_WORDS for i in (1, 2, 3)]


def lag_of(name):
    for part in ("upperarm", "lowerarm", "hand"):
        if name.startswith(part):
            return LAG[part]
    return LAG["fingers"]


def solve(rig, gesture, t, shoulder):
    """Each moving arm bone's own rotation in the gesture's pose at time t, from rest."""
    wrist, pole, finger, palm = target_at(gesture, t)
    rig_poses.apply(rig, {gesture["side"]: {"reach": (tuple(shoulder + Vector(wrist)), pole),
                                            "hand": (finger, palm), "fingers": gesture["shape"]}})
    return {n: rig.pose.bones[n].matrix_basis.to_quaternion() for s in sides(gesture) for n in arm_bones(s)}


def sample(rig, number, rest, shoulder):
    """Per-frame rotations (bone -> list of quaternions) for one gesture, frames 0..N."""
    g = GESTURES[number]
    frames = round(g["seconds"] * cv.FPS)
    down_by = g["seconds"] - SETTLE
    weight = [envelope(f / cv.FPS, 0.0, g["up_by"], g["down_from"], down_by) for f in range(frames + 1)]
    solved = [solve(rig, g, f / cv.FPS, shoulder) for f in range(frames + 1)]
    out = {}
    for name in solved[0]:
        base, lag, track = rest[name].to_quaternion(), lag_of(name), []
        for f in range(frames + 1):
            k = max(f - lag, 0)
            target = solved[k][name].copy()
            if base.dot(target) < 0:
                target.negate()
            track.append(base.slerp(target, weight[k]))
        out[name] = track
    glance = g.get("glance")
    if glance:
        sign = -1.0 if g["side"] == "r" else 1.0  # +Z turns her face to her left (+x)
        turns = [sign * math.radians(glance["degrees"]) * envelope(f / cv.FPS, glance["up_from"], glance["up_by"],
                                                                     glance["down_from"], glance["down_by"])
                 for f in range(frames + 1)]
        out["neck_01"] = [("neck", 0.3 * a) for a in turns]
        out["head"] = [("head", 0.7 * a) for a in turns]
    rig_poses.reset(rig)
    return out, frames, weight


def pose_frame(rig, rest, samples, f):
    """Put the rig in frame f of a sampled gesture: idle arms, the gesture's bones, the glance."""
    rig_poses.reset(rig)
    for name, held in rest.items():
        rig.pose.bones[name].matrix_basis = held.copy()
    bpy.context.view_layer.update()
    for name, track in samples.items():
        if isinstance(track[f], tuple):
            continue
        rig.pose.bones[name].matrix_basis = track[f].to_matrix().to_4x4()
    bpy.context.view_layer.update()
    for name in ("neck_01", "head"):
        if name in samples:
            rig_poses.rotate(rig, name, Quaternion(Vector((0, 0, 1)), samples[name][f][1]))


def build(rig, number, rest, samples, frames):
    """Key action MO-GES-0n-placeholder from the samples, frames 1..N+1, Euler like the idle loops."""
    name = clip_name(number)
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    make_idle.assign(rig, action)
    keyed = list(samples)
    for bone in keyed:
        rig.pose.bones[bone].rotation_mode = "XYZ"
    previous = {}
    for f in range(frames + 1):
        pose_frame(rig, rest, samples, f)
        for bone in keyed:
            pb = rig.pose.bones[bone]
            euler = pb.matrix_basis.to_quaternion().to_euler("XYZ", previous.get(bone, pb.rotation_euler))
            pb.rotation_euler = euler
            previous[bone] = euler.copy()
            pb.keyframe_insert("rotation_euler", frame=f + 1, group=bone)
    for curve in action_curves(action):
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"  # every frame is keyed; Bezier handles would overshoot between them
        curve.update()
    return action


def skin(obj, mesh, words, side, groups):
    """World positions of the vertices mostly weighted to bones named with `words` on `side`."""
    out = []
    for v in mesh.vertices:
        share = sum(e.weight for e in v.groups if groups[e.group].endswith(f"_{side}")
                    and any(w in groups[e.group] for w in words))
        if share > 0.6:
            out.append(obj.matrix_world @ v.co)
    return out


def measure(rig, action, number, rest, samples, frames, weight):
    """Play the action and read the evaluated rig and meshes."""
    g = GESTURES[number]
    scene = bpy.context.scene
    make_idle.assign(rig, action)
    first, last = {}, {}
    wrists = {s: [] for s in ("l", "r")}
    for f in range(frames + 1):
        scene.frame_set(f + 1)
        for s in ("l", "r"):
            wrists[s].append(rig.pose.bones[f"hand_{s}"].head.copy())
        if f in (0, frames):
            (first if f == 0 else last).update({n: rig.pose.bones[n].matrix_basis.to_quaternion() for n in samples})
    seam = 0.0
    for n in samples:
        home = rest[n].to_quaternion() if n in rest else Quaternion()
        seam = max(seam, math.degrees(first[n].rotation_difference(home).angle),
                   math.degrees(last[n].rotation_difference(home).angle))
    speed = max((b - a).length * cv.FPS for s in sides(g) for a, b in zip(wrists[s], wrists[s][1:]))

    body = bpy.data.objects["Body"]
    others = [bpy.data.objects[n] for n in ("Top", "Bottom") if n in bpy.data.objects]
    for obj in (body, *others):
        obj.hide_viewport = False
    names = {obj.name: {gr.index: gr.name for gr in obj.vertex_groups} for obj in (body, *others)}
    gap, inside, apart = 1.0, 0, 1.0
    for f in range(0, frames + 1, 2):
        scene.frame_set(f + 1)
        graph = bpy.context.evaluated_depsgraph_get()
        trees, arm, hands = [], [], {}
        for obj in (body, *others):
            shown = obj.evaluated_get(graph)
            mesh = shown.to_mesh()
            points = [obj.matrix_world @ v.co for v in mesh.vertices]
            groups = names[obj.name]
            if obj is body:
                for s in ("l", "r"):
                    hands[s] = skin(obj, mesh, cv.HAND_BONE_WORDS, s, groups)
                    if s in sides(g):
                        arm += skin(obj, mesh, ("lowerarm", *cv.HAND_BONE_WORDS), s, groups)
            trunk = {v.index for v in mesh.vertices
                     if sum(e.weight for e in v.groups if any(w in groups[e.group] for w in ("pelvis", "thigh", "spine"))) > 0.6}
            faces = [tuple(p.vertices) for p in mesh.polygons if all(i in trunk for i in p.vertices)]
            if faces:
                trees.append(BVHTree.FromPolygons(points, faces))
            shown.to_mesh_clear()
        for point in arm:
            for tree in trees:
                near, normal, _, distance = tree.find_nearest(point, 0.08)
                if near is None:
                    continue
                if distance > 0.002 and (point - near).normalized().dot(normal) < -0.7:
                    inside += 1
                else:
                    gap = min(gap, distance)
        if g["side"] == "both":
            tree = KDTree(len(hands["r"]))
            for i, p in enumerate(hands["r"]):
                tree.insert(p, i)
            tree.balance()
            apart = min(apart, min(tree.find(p)[2] for p in hands["l"]))
    for obj in (body, *others):
        obj.hide_viewport = True

    curves = action_curves(action)
    start, end = action.frame_range
    result = {
        "what": g["what"], "side": g["side"], "hand_shape": g["shape"],
        "seconds": round(frames / cv.FPS, 3), "frames": frames + 1,
        "stroke_frame": 1 + round(min(keys_of(g)[-1][0], g["down_from"]) * cv.FPS),
        "peak_weight": round(max(weight), 3),
        "bones_keyed": len(samples), "channels": len(curves),
        "lag_frames": dict(LAG),
        "seam_deg": round(seam, 4),
        "wrist_peak_speed_m_s": round(speed, 2),
        "arm_gap_mm": round(gap * 1000, 1), "arm_vertices_inside": inside,
        "hands_apart_mm": round(apart * 1000, 1) if g["side"] == "both" else None,
        "frame_range": [int(start), int(end)],
    }
    lo, hi = LIMITS["seconds"]
    result["failures"] = [text for bad, text in (
        (not lo <= result["seconds"] <= hi, "outside 1 to 4 s"),
        (seam > LIMITS["seam_deg"], "does not start and end in the idle pose"),
        (inside > 0, "a hand or forearm goes into the body or clothes"),
        (gap * 1000 < LIMITS["arm_gap_mm"], "a hand or forearm comes closer than 15 mm to the body or clothes"),
        (g["side"] == "both" and apart * 1000 < LIMITS["hands_apart_mm"], "the hands come within 30 mm of each other"),
        (speed > LIMITS["wrist_speed_m_s"], "the wrist moves faster than 2.5 m/s"),
    ) if bad]
    return result


def render(rig, rest, gestures, folder):
    """Prompt M3 VERIFY: each gesture's key pose, front and three-quarter, then all five in sequence."""
    folder.mkdir(parents=True, exist_ok=True)
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            obj.hide_viewport = False
    for number, (action, report) in gestures.items():
        # Blender keeps the last pose on bones an action does not key: put the other arm, the neck
        # and the head back in the idle pose, or a one-arm still shows the previous gesture's arm.
        rig_poses.reset(rig)
        for name, held in rest.items():
            rig.pose.bones[name].matrix_basis = held.copy()
        make_idle.assign(rig, action)
        make_idle.render_stills(folder / f"{action.name}_key", frame=report["stroke_frame"])
    # One action with every gesture back to back and half a second of idle pose between them.
    gap = cv.FPS // 2
    sequence = bpy.data.actions.new("MO-GES-SEQUENCE")
    make_idle.assign(rig, sequence)
    tracks = {}
    for number, (action, report) in gestures.items():
        for curve in action_curves(action):
            tracks.setdefault(number, {})[(curve.data_path.split('"')[1], curve.array_index)] = curve
    bones = sorted({bone for per in tracks.values() for bone, _ in per})
    for bone in bones:
        rig.pose.bones[bone].rotation_mode = "XYZ"
    home = {b: (rest[b].to_euler("XYZ") if b in rest else (0.0, 0.0, 0.0)) for b in bones}
    at = 1
    for number, (action, report) in gestures.items():
        for f in range(1, report["frames"] + gap + 1):
            local = min(f, report["frames"])
            for bone in bones:
                pb = rig.pose.bones[bone]
                pb.rotation_euler = [tracks[number][(bone, i)].evaluate(local) if (bone, i) in tracks[number]
                                     else home[bone][i] for i in range(3)]
                pb.keyframe_insert("rotation_euler", frame=at, group=bone)
            at += 1
    scene, _ = make_idle.stage()
    scene.frame_start, scene.frame_end = 1, at - 1
    if hasattr(scene.render.image_settings, "media_type"):  # Blender 5: video is its own media type
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.filepath = str(folder / "MO-GES_sequence.mp4")
    bpy.ops.render.render(animation=True)
    return at - 1


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="the avatar whose rig the gestures are built on")
    parser.add_argument("--only", type=int, nargs="*", help="gesture numbers to build (default: all five)")
    parser.add_argument("--render", help="folder for key-pose stills and the sequence video")
    parser.add_argument("--out", help="where to write the actions (default assets/motion/master/gestures.blend)")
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
    shoulder = rig_poses.head(rig, "upperarm_l")
    rest = make_idle.arm_pose(rig)
    report, built = {"rig": rig.name, "bones": len(rig.data.bones), "shoulder": [round(x, 3) for x in shoulder],
                     "gestures": {}}, {}
    for number in args.only or sorted(GESTURES):
        samples, frames, weight = sample(rig, number, rest, shoulder)
        action = build(rig, number, rest, samples, frames)
        result = measure(rig, action, number, rest, samples, frames, weight)
        report["gestures"][action.name] = result
        built[number] = (action, result)
    failed = {n: r["failures"] for n, r in report["gestures"].items() if r["failures"]}
    if not failed:
        out = Path(args.out) if args.out else cv.repo_root() / "assets" / "motion" / "master" / "gestures.blend"
        out.parent.mkdir(parents=True, exist_ok=True)
        bpy.data.libraries.write(str(out), {a for a, _ in built.values()}, fake_user=True, compress=True)
        report["written"] = str(out)
    print("GESTURES " + json.dumps(report), flush=True)
    print(json.dumps(report, indent=2), flush=True)
    if failed:
        sys.exit(f"gestures failed their limits, nothing written: {failed}")
    if args.render:
        report["sequence_frames"] = render(rig, rest, built, Path(args.render))


if __name__ == "__main__":
    main()
