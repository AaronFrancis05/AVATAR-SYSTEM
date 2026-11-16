"""M1: seamless idle loops MO-IDLE-01 to 04 on the shared rig (prompt M1).

    blender AV-01_Amara.blend --background --python scripts/blender/motion/make_idle.py -- --id AV-01
    ... -- --id AV-01 --render 1     # also render loop 1 twice back to back (renders/motion/)

Builds each loop from the open avatar's rig, measures it, and writes the actions alone to
assets/motion/master/idle.blend. The avatar file is never saved from here.

A loop is breathing on the upper spine, a slow weight shift on the hips with the feet locked, a
small head drift, and blinks. Each moving part completes whole cycles inside the loop, so frame
N+1 is frame 1 by construction. The prompt asks for F-curve noise modifiers; those do not repeat
and would jump at the seam, so the drift is a sum of whole-cycle sine waves with seeded phases.

The arms hang at the sides in one fixed pose (ARMS): the rig rests in an A-pose, arms out at 47
degrees, which is not how anyone stands. Arm and hand bones hold the same value on every frame,
so gestures layer on top (prompt M1); the collarbones turn against the breathing so the hands
stay where they hang. The hips shift over planted feet, so the gap between the hanging arms and
the hips, legs and clothes is measured through the loop (ARM_CLEARANCE). The rig has no leg IK and its legs are
almost straight at rest: the hips sit PELVIS_DROP lower through the loop and each leg is solved
back to its rest ankle every frame, then the foot is put back on its rest matrix.

Blinks are keys on eyeBlinkLeft/Right of every mesh that has them, in the same action (one slot
per mesh). Rates follow Bentivoglio et al. 1997 (about 17 a minute at rest); the lid closes
faster than it opens.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "avatars"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
import conventions as cv  # noqa: E402
import rig_poses  # noqa: E402
from check_asset import action_curves  # noqa: E402

# Loop number: length in seconds (8 to 12), whole breaths in it (0.2 to 0.33 Hz), seed.
LOOPS = {1: {"seconds": 12, "breaths": 3, "seed": 11},
         2: {"seconds": 10, "breaths": 3, "seed": 23},
         3: {"seconds": 9, "breaths": 2, "seed": 37},
         4: {"seconds": 11, "breaths": 3, "seed": 53}}

# Prompt M1 limits, and what the loops aim for inside them.
CHEST_RISE_LIMIT, CHEST_RISE = 0.010, 0.005     # metres, at the breastbone
HEAD_DRIFT_LIMIT, HEAD_DRIFT = 3.0, 2.4         # degrees from the rest pose
WEIGHT_SHIFT = 0.020                            # metres, side to side in total
HAND_LIMIT = 0.010                              # metres, with the hip shift taken out
FOOT_LIMIT = 0.001                              # metres: more than this is a sliding foot
PELVIS_DROP = 0.004                             # metres: bends the knees enough to reach the ankles
PELVIS_ROLL = 0.2                               # degrees of hip tilt at the end of the shift
CLAVICLE_LIFT = 0.2                             # degrees the shoulders rise on a full breath
BLINK_GAP = (2.0, 6.0)                          # seconds between blinks
BLINK_FRAMES = (2, 3)                           # frames to close, frames to open (about 167 ms)
BREASTBONE = Vector((0.0, -0.11, 0.06))         # from the spine_03 head, armature space, at rest

SPINE = ("spine_02", "spine_03")
KEYED = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r",
         "thigh_l", "thigh_r", "calf_l", "calf_r", "foot_l", "foot_r")
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

# The hanging arms, as a rig_poses pose for the left side (the right mirrors it): upper arm a
# little out from the body, forearm a little further out (the elbow's carrying angle), elbow
# slightly bent forward, palm to the thigh, fingers relaxed. Closer in, the hands touched the
# trousers (x 0.20 and 0.13: 82 skin vertices inside at rest, measured 2026-11-16).
ARMS = {"aim": {"upperarm": (0.28, 0.03, -1.0), "lowerarm": (0.35, -0.18, -1.0)},
        "hand": ((0.05, -0.12, -1.0), (-1.0, 0.15, 0.0)), "fingers": "relaxed"}
ARM_BONES = tuple(f"{bone}_{side}" for side in ("l", "r") for bone in
                  ("upperarm", "lowerarm", "hand", *(f"{f}_0{i}" for f in ("thumb", *rig_poses.FINGERS) for i in (1, 2, 3))))
ARM_CLEARANCE = 0.015  # metres between the hands and forearms and the hips, legs and clothes


def wave(rng, cycles=(1, 2, 3), weights=(1.0, 0.5, 0.25)):
    """A repeating curve over phase 0..1 with peak size 1: whole-cycle sines, seeded phases."""
    phases = [rng.uniform(0, 2 * math.pi) for _ in cycles]

    def raw(t):
        return sum(w * math.sin(2 * math.pi * c * t + p) for c, w, p in zip(cycles, weights, phases))

    peak = max(abs(raw(i / 720)) for i in range(720))
    return lambda t: raw(t) / peak


def breath(t, breaths):
    """0 (breathed out) to 1 (full), with a short rest at the bottom of each breath."""
    phi = 2 * math.pi * breaths * t
    return 0.5 - 0.5 * math.cos(phi - 0.4 * math.sin(phi))


def blink_frames(rng, seconds):
    """Frames at which a blink starts: gaps of 2 to 6 s, also across the seam, never even."""
    count = max(2, round(seconds / 3.6))
    for _ in range(2000):
        gaps = [rng.uniform(*BLINK_GAP) for _ in range(count)]
        gaps = [g * seconds / sum(gaps) for g in gaps]
        uneven = all(abs(a - b) > 0.5 for i, a in enumerate(gaps) for b in gaps[i + 1:])
        if uneven and all(BLINK_GAP[0] <= g <= BLINK_GAP[1] for g in gaps):
            break
    else:
        sys.exit(f"no blink pattern fits a {seconds} s loop")
    first = rng.uniform(0.6, gaps[-1] - 0.6)  # the last gap runs across the seam to the first blink
    starts, at = [], first
    for gap in gaps:
        starts.append(round(at * cv.FPS) + 1)
        at += gap
    return starts


def rest_marks(rig):
    """Where things are at rest: ankles, foot matrices, hands, and the points the loop is measured at."""
    rig_poses.reset(rig)
    marks = {"breastbone": rig_poses.head(rig, "spine_03") + BREASTBONE,
             "spine_03": rig.pose.bones["spine_03"].matrix.copy(),
             "pelvis": rig_poses.head(rig, "pelvis"),
             "head": rig.pose.bones["head"].matrix.to_quaternion()}
    for side in ("l", "r"):
        marks[f"ankle_{side}"] = rig_poses.head(rig, f"foot_{side}")
        marks[f"foot_{side}"] = rig.pose.bones[f"foot_{side}"].matrix.copy()
        marks[f"toe_{side}"] = rig.pose.bones[f"ball_{side}"].tail.copy()
        marks[f"hand_{side}"] = rig_poses.head(rig, f"hand_{side}")
    return marks


def arm_pose(rig):
    """The hanging-arm pose as each arm bone's own rotation, the same on every frame."""
    rig_poses.apply(rig, {"both": ARMS})
    held = {name: rig.pose.bones[name].matrix_basis.copy() for name in ARM_BONES}
    rig_poses.reset(rig)
    return held


def plant(rig, side, marks):
    """Solve the leg back to its rest ankle, knee forward, and put the foot on its rest matrix."""
    thigh, calf, foot = f"thigh_{side}", f"calf_{side}", f"foot_{side}"
    hip, ankle = rig_poses.head(rig, thigh), marks[f"ankle_{side}"]
    l1, l2 = rig.data.bones[thigh].length, rig.data.bones[calf].length
    reach = ankle - hip
    dist = min(reach.length, (l1 + l2) * 0.99999)
    along = reach.normalized()
    bend = (-Y - along * (-Y).dot(along)).normalized()
    x = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    knee = hip + along * x + bend * math.sqrt(max(l1 * l1 - x * x, 0.0))
    rig_poses.aim(rig, thigh, knee - hip)
    rig_poses.aim(rig, calf, ankle - rig_poses.head(rig, calf))
    rig.pose.bones[foot].matrix = marks[f"foot_{side}"]
    rig.pose.bones[foot].location = (0, 0, 0)
    bpy.context.view_layer.update()


def pose(rig, marks, arms, curves, t, breaths, spine_angle):
    """Put the rig in the loop's pose at phase t (0..1)."""
    rig_poses.reset(rig)
    for name, held in arms.items():
        rig.pose.bones[name].matrix_basis = held.copy()
    shift = curves["shift"](t)
    pelvis = rig.pose.bones["pelvis"]
    pelvis.matrix = Matrix.Translation((shift * WEIGHT_SHIFT / 2, 0, -PELVIS_DROP)) @ pelvis.matrix
    bpy.context.view_layer.update()
    roll = math.radians(PELVIS_ROLL) * shift
    rig_poses.rotate(rig, "pelvis", Quaternion(Y, roll))
    rig_poses.rotate(rig, "spine_01", Quaternion(Y, -roll))  # shoulders stay level over tilted hips
    for side in ("l", "r"):
        plant(rig, side, marks)
    air = breath(t, breaths)
    for name in SPINE:
        rig_poses.rotate(rig, name, Quaternion(X, spine_angle * air))
    back = Quaternion(X, -spine_angle * air * len(SPINE))  # head and arms do not lean with the chest
    rig_poses.rotate(rig, "neck_01", back)
    for side, sign in (("l", 1), ("r", -1)):
        rig_poses.rotate(rig, f"clavicle_{side}", back)
        rig_poses.rotate(rig, f"clavicle_{side}", Quaternion(Y, -sign * math.radians(CLAVICLE_LIFT) * air))
    drift = math.radians(curves["drift_scale"])
    turn = Quaternion(Z, drift * curves["yaw"](t)) @ Quaternion(X, 0.6 * drift * curves["pitch"](t)) \
        @ Quaternion(Y, 0.4 * drift * curves["roll"](t))
    rig_poses.rotate(rig, "head", turn)


def spine_angle_for(rig, marks, rise):
    """Radians on each spine bone that lift the breastbone by `rise` on a full breath."""
    def lift(angle):
        rig_poses.reset(rig)
        for name in SPINE:
            rig_poses.rotate(rig, name, Quaternion(X, angle))
        now = rig.pose.bones["spine_03"].matrix @ marks["spine_03"].inverted() @ marks["breastbone"]
        return (now - marks["breastbone"]).length, (now - marks["breastbone"]).z

    probe = math.radians(1.0)
    size, up = lift(probe)
    sign = 1.0 if up > 0 else -1.0  # the chest goes up and out on the in-breath
    return sign * probe * rise / size


def drift_scale(curves):
    """Degrees to give the head drift so its largest turn is HEAD_DRIFT."""
    worst = 0.0
    for i in range(720):
        t = i / 720
        q = Quaternion(Z, curves["yaw"](t)) @ Quaternion(X, 0.6 * curves["pitch"](t)) @ Quaternion(Y, 0.4 * curves["roll"](t))
        worst = max(worst, q.angle)
    return HEAD_DRIFT / worst


def assign(owner, action):
    """Give `owner` (an object or a shape-key block) the action; Blender 5 picks or makes its slot."""
    data = owner.animation_data or owner.animation_data_create()
    data.action = action
    if hasattr(data, "action_slot") and data.action_slot is None:
        fitting = [s for s in action.slots if s.target_id_type in ("UNSPECIFIED", owner.id_type)
                   and s.name_display == owner.name]
        if fitting:
            data.action_slot = fitting[0]


def blink_meshes():
    return [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys
            and all(n in o.data.shape_keys.key_blocks for n in ("eyeBlinkLeft", "eyeBlinkRight"))]


def build(rig, number, marks, arms):
    """Create action MO-IDLE-0n from scratch. Returns (action, what was planned)."""
    spec = LOOPS[number]
    name = f"MO-IDLE-{number:02d}"
    if not 8 <= spec["seconds"] <= 12 or not 0.2 <= spec["breaths"] / spec["seconds"] <= 0.34:
        sys.exit(f"{name}: {spec} is outside 8-12 s or 0.2-0.33 breaths a second")
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    rng = random.Random(spec["seed"])
    curves = {key: wave(rng) for key in ("yaw", "pitch", "roll")}
    curves["shift"] = wave(rng, cycles=(1, 2), weights=(1.0, 0.25))
    curves["drift_scale"] = drift_scale(curves)
    angle = spine_angle_for(rig, marks, CHEST_RISE)
    frames = spec["seconds"] * cv.FPS
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    assign(rig, action)
    for bone in KEYED + ARM_BONES:
        rig.pose.bones[bone].rotation_mode = "XYZ"
    for step in range(frames + 1):
        pose(rig, marks, arms, curves, (step % frames) / frames, spec["breaths"], angle)
        if step in (0, frames):  # the arms hold one pose: a key at each end is the whole curve
            for bone in ARM_BONES:
                rig.pose.bones[bone].keyframe_insert("rotation_euler", frame=step + 1, group=bone)
        for bone in KEYED:
            rig.pose.bones[bone].keyframe_insert("rotation_euler", frame=step + 1, group=bone)
        rig.pose.bones["pelvis"].keyframe_insert("location", frame=step + 1, group="pelvis")
    blinks = blink_frames(rng, spec["seconds"])
    close, reopen = BLINK_FRAMES
    for obj in blink_meshes():
        assign(obj.data.shape_keys, action)
        for key in ("eyeBlinkLeft", "eyeBlinkRight"):
            block = obj.data.shape_keys.key_blocks[key]
            points = [(1, 0.0), (frames + 1, 0.0)]
            for start in blinks:
                points += [(start, 0.0), (start + close, 1.0), (start + close + reopen, 0.0)]
            for frame, value in points:
                block.value = value
                block.keyframe_insert("value", frame=frame)
            block.value = 0.0
    for curve in action_curves(action):
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR" if "key_blocks" in curve.data_path else "BEZIER"
        curve.modifiers.new("CYCLES")  # the loop repeats in Blender; exports sample the keys
        curve.update()
    return action, {"seconds": spec["seconds"], "frames": frames, "breaths_per_second": round(spec["breaths"] / spec["seconds"], 3),
                    "blink_starts": blinks, "blinks_per_minute": round(len(blinks) * 60 / spec["seconds"], 1),
                    "spine_degrees_each": round(math.degrees(angle), 3)}


def clearance(frames):
    """Smallest gap through the loop between the skin of the hands and forearms and the hips, legs
    and clothes, and how many of those skin vertices are inside one of them. Sampled twice a second."""
    scene = bpy.context.scene
    body = bpy.data.objects["Body"]
    others = [bpy.data.objects[name] for name in ("Top", "Bottom") if name in bpy.data.objects]
    for obj in (body, *others):
        obj.hide_viewport = False
    groups = {obj.name: {g.index: g.name for g in obj.vertex_groups} for obj in (body, *others)}

    def share(vertex, words, names=groups["Body"]):
        return sum(e.weight for e in vertex.groups if any(w in names[e.group] for w in words))

    gap, inside = 1.0, 0
    for frame in range(1, frames + 1, cv.FPS // 2):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        trees, arm = [], []
        for obj in (body, *others):
            shown = obj.evaluated_get(graph)
            mesh = shown.to_mesh()
            points = [obj.matrix_world @ v.co for v in mesh.vertices]
            faces = [tuple(p.vertices) for p in mesh.polygons]
            if obj is body:
                arm = [points[v.index] for v in mesh.vertices if share(v, ("lowerarm", *cv.HAND_BONE_WORDS)) > 0.6]
            # Trunk and legs only: the forearm skin by the elbow sits inside the sleeve, which is
            # not a collision (it counted 7 to 19 vertices "inside" with a 52 mm gap).
            trunk = {v.index for v in mesh.vertices if share(v, ("pelvis", "thigh", "spine"), groups[obj.name]) > 0.6}
            faces = [f for f in faces if all(i in trunk for i in f)]
            if faces:
                trees.append(BVHTree.FromPolygons(points, faces))
            shown.to_mesh_clear()
        for point in arm:
            for tree in trees:
                near, normal, _, distance = tree.find_nearest(point, 0.08)
                if near is None:
                    continue
                # Inside means behind the face it is nearest to; beside an open edge (the shirt
                # hem) the nearest point is on the edge and the face's side says nothing.
                if distance > 0.002 and (point - near).normalized().dot(normal) < -0.7:
                    inside += 1
                else:
                    gap = min(gap, distance)
    for obj in (body, *others):
        obj.hide_viewport = True
    return {"arm_gap_mm": round(gap * 1000, 1), "arm_vertices_inside": inside}


def measure(rig, action, marks, frames):
    """Play the action and read what moved. Every figure is from the evaluated rig, not the plan."""
    scene = bpy.context.scene
    track = {key: [] for key in ("breastbone", "hand_l", "hand_r", "ankle_l", "ankle_r", "toe_l", "toe_r", "pelvis")}
    head_turn = []
    for frame in range(1, frames + 2):
        scene.frame_set(frame)
        bones = rig.pose.bones
        track["breastbone"].append(bones["spine_03"].matrix @ marks["spine_03"].inverted() @ marks["breastbone"])
        track["pelvis"].append(bones["pelvis"].head.copy())
        for side in ("l", "r"):
            track[f"hand_{side}"].append(bones[f"hand_{side}"].head.copy())
            track[f"ankle_{side}"].append(bones[f"foot_{side}"].head.copy())
            track[f"toe_{side}"].append(bones[f"ball_{side}"].tail.copy())
        head_turn.append(math.degrees(bones["head"].matrix.to_quaternion().rotation_difference(marks["head"]).angle))

    def travel(points):  # largest distance between any two frames
        return max((a - b).length for a in points for b in points[::7])

    def mm(value):
        return round(value * 1000, 2)

    carried = {side: [h - p for h, p in zip(track[f"hand_{side}"], track["pelvis"])] for side in ("l", "r")}
    curves = action_curves(action)
    start, end = action.frame_range
    result = {
        "chest_rise_mm": mm(max(p.z for p in track["breastbone"]) - min(p.z for p in track["breastbone"])),
        "breastbone_travel_mm": mm(travel(track["breastbone"])),
        "weight_shift_mm": mm(max(p.x for p in track["pelvis"]) - min(p.x for p in track["pelvis"])),
        "head_turn_from_rest_deg": round(max(head_turn), 2),
        "hand_travel_mm": mm(max(travel(track["hand_l"]), travel(track["hand_r"]))),
        "hand_travel_without_hip_shift_mm": mm(max(travel(carried["l"]), travel(carried["r"]))),
        "foot_slide_mm": mm(max(max((p - marks[f"{part}_{side}"]).length for p in track[f"{part}_{side}"])
                                for part in ("ankle", "toe") for side in ("l", "r"))),
        "seam_channels_differing": sum(1 for c in curves if abs(c.evaluate(start) - c.evaluate(end)) > 1e-3),
        "seam_largest_difference": max(abs(c.evaluate(start) - c.evaluate(end)) for c in curves),
        "keys_outside_range": sum(1 for c in curves for k in c.keyframe_points if not start <= k.co.x <= end),
        "channels": len(curves),
        "arm_or_hand_channels_moving": sum(
            1 for c in curves if any(w in c.data_path for w in ("arm", *cv.HAND_BONE_WORDS))
            and max(k.co.y for k in c.keyframe_points) - min(k.co.y for k in c.keyframe_points) > 1e-6),
        "slots": [s.name_display for s in action.slots] if hasattr(action, "slots") else [],
        "frame_range": [int(start), int(end)],
    }
    result.update(clearance(frames))
    result["failures"] = [text for bad, text in (
        (result["chest_rise_mm"] > CHEST_RISE_LIMIT * 1000, "chest rises more than 1 cm"),
        (result["head_turn_from_rest_deg"] > HEAD_DRIFT_LIMIT, "head turns more than 3 degrees"),
        (result["weight_shift_mm"] > WEIGHT_SHIFT * 1000 + 0.5, "weight shift over 2 cm"),
        (result["hand_travel_without_hip_shift_mm"] > HAND_LIMIT * 1000, "hands move more than 1 cm"),
        (result["foot_slide_mm"] > FOOT_LIMIT * 1000, "feet slide"),
        (result["seam_channels_differing"] > 0, "first and last frames differ"),
        (result["keys_outside_range"] > 0, "keys outside the clip"),
        (result["arm_or_hand_channels_moving"] > 0, "arm or hand bones move"),
        (result["arm_vertices_inside"] > 0, "a hand or forearm goes into the body or clothes"),
        (result["arm_gap_mm"] < ARM_CLEARANCE * 1000, "a hand or forearm is closer than 15 mm to the body or clothes"),
        (int(end - start) != frames, "wrong length"),
    ) if bad]
    return result


def stage():
    """Camera, lights and quick render settings for the checks below."""
    scene = bpy.context.scene
    for obj in [o for o in bpy.data.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj)
    camera = bpy.data.objects.new("CAM_idle", bpy.data.cameras.new("CAM_idle"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 50
    camera.location = Vector((0.0, -3.4, 1.05))
    camera.rotation_euler = (Vector((0, 0, 0.92)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    for name, energy, angles in (("key", 3.0, (50, 0, -30)), ("fill", 1.0, (60, 0, 50))):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        light.data.energy = energy
        light.rotation_euler = [math.radians(a) for a in angles]
        scene.collection.objects.link(light)
    world = bpy.data.worlds.new("idle")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.62, 0.64, 0.68, 1)
    scene.world = world
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 8  # a seam check, not a beauty render: about 8 s a frame otherwise
    for obj in bpy.data.objects:
        for modifier in obj.modifiers:
            if modifier.type == "SUBSURF":
                modifier.show_render = False
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 480, 854, 100
    scene.render.fps = cv.FPS
    return scene, camera


def render_stills(path, frame=1):
    """Front and three-quarter stills of one frame, to look at the pose."""
    scene, camera = stage()
    scene.frame_set(frame)
    if hasattr(scene.render.image_settings, "media_type"):  # a video render before leaves it on VIDEO
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    path.parent.mkdir(parents=True, exist_ok=True)
    for view, place in (("front", (0.0, -3.4, 1.05)), ("side", (2.4, -2.4, 1.05))):
        camera.location = Vector(place)
        camera.rotation_euler = (Vector((0, 0, 0.92)) - camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = f"{path}_{view}.png"
        bpy.ops.render.render(write_still=True)


def render_twice(frames, path):
    """Prompt M1 VERIFY: the loop twice back to back at 480p, to look for a jump at the seam."""
    scene, _ = stage()
    scene.frame_start, scene.frame_end = 1, frames * 2
    if hasattr(scene.render.image_settings, "media_type"):  # Blender 5: video is its own media type
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.filepath = str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(animation=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="the avatar whose rig the loops are built on")
    parser.add_argument("--only", type=int, nargs="*", help="loop numbers to build (default: all four)")
    parser.add_argument("--render", type=int, nargs="*", default=[], help="loop numbers to render twice over")
    parser.add_argument("--stills", type=int, nargs="*", default=[], help="loop numbers to render frame 1 of, front and side")
    parser.add_argument("--out", help="where to write the actions (default assets/motion/master/idle.blend)")
    args = parser.parse_args(argv)
    cv.require_spec(args.id)
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        sys.exit("no armature in the open file")
    if bpy.context.scene.render.fps != cv.FPS:
        sys.exit(f"scene is {bpy.context.scene.render.fps} fps, clips are {cv.FPS}")
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for obj in meshes:  # posing 300 frames re-evaluates every visible mesh otherwise
        obj.hide_viewport = True
    if rig.animation_data:
        rig.animation_data.action = None
    marks = rest_marks(rig)
    arms = arm_pose(rig)
    report, actions = {"rig": rig.name, "bones": len(rig.data.bones), "loops": {}}, []
    for number in args.only or sorted(LOOPS):
        action, plan = build(rig, number, marks, arms)
        plan.update(measure(rig, action, marks, plan["frames"]))
        report["loops"][action.name] = plan
        actions.append(action)
    failed = {name: loop["failures"] for name, loop in report["loops"].items() if loop["failures"]}
    if not failed:
        out = Path(args.out) if args.out else cv.repo_root() / "assets" / "motion" / "master" / "idle.blend"
        out.parent.mkdir(parents=True, exist_ok=True)
        bpy.data.libraries.write(str(out), set(actions), fake_user=True, compress=True)
        report["written"] = str(out)
    print(json.dumps(report, indent=2), flush=True)
    if failed:
        sys.exit(f"idle loops failed their limits, nothing written: {failed}")
    # Renders come last: EEVEE crashed mid-video on this laptop (2026-11-16), which must not lose the loops.
    for obj in meshes:
        obj.hide_viewport = False
    folder = cv.repo_root() / "renders" / "motion"
    for action in actions:
        number = int(action.name[-2:])
        if number not in args.render + args.stills:
            continue
        assign(rig, action)
        for obj in blink_meshes():
            assign(obj.data.shape_keys, action)
        if number in args.stills:
            render_stills(folder / f"{action.name}_still")
        if number in args.render:
            render_twice(report["loops"][action.name]["frames"], folder / f"{action.name}_twice.mp4")


if __name__ == "__main__":
    main()
