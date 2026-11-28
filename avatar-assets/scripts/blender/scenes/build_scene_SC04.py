"""SC-04 signing backdrop (prompt C5): the set every sign-language clip plays on.

    blender AV-01_Amara.blend --background --python scripts/blender/scenes/build_scene_SC04.py -- \
        --id AV-01 --out <dir> [--samples 16] [--no-render] [--save <file.blend>]

Builds, in memory (the avatar file is never saved over):
    BACKDROP   a flat plane 2 m behind the avatar, plain mid-blue (sRGB 0.20, 0.33, 0.55). It is an
               emission surface, so no light or shadow can change it: the colour reads the same in
               every frame and nothing shadows it.
    lights     two large soft area lights at 30 degrees either side of the camera axis, at chest
               height, and a soft top fill: flat front light so hands and face read clearly.
    CAM_sign_16x9, CAM_sign_9x16, CAM_sign_1x1
               level, straight-on cameras, one per aspect. Each is framed from the signing space:
               waist to above the head, widened to hold every hand vertex of the MO-RIG-TEST hand
               poses in signing space (all but arms_up) with a margin, so no hand there can leave
               the frame in any aspect (C5 STOP IF).

check_signing_space() then puts the rig in each of the 10 poses (rig_poses.POSES without t_pose and
a_pose), projects every hand and finger vertex of the evaluated body through each camera, and
reports the closest any of them comes to a frame edge. Writes, into --out:
    sign_<pose>_<aspect>.png   one still per pose and aspect (the contact sheet's cells)
    sc04.json                  camera placements, per-pose hand bounds and margins, pass or fail

This scene only frames and lights. It never makes or changes sign motion: real signs come only
from recorded files in assets/motion/sign/ (preview_sign_motion.py, prompt M6), and the test poses
here are the rig test, not signs.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1] / "lib"))
sys.path.insert(0, str(HERE.parents[1] / "avatars"))
import conventions as cv  # noqa: E402
import rig_poses  # noqa: E402

BACKDROP_SRGB = (0.20, 0.33, 0.55)
BACKDROP_BEHIND = 2.0      # metres behind the avatar
ASPECTS = {"16x9": (1280, 720), "9x16": (720, 1280), "1x1": (960, 960)}
LENS = 50.0
SENSOR = 36.0              # mm; Blender fits it to the longer side (sensor_fit AUTO)
MARGIN = 0.06              # share of the frame kept clear of hands on every side when framing
PASS_MARGIN = 0.02         # the check fails if any hand vertex comes closer than this to an edge
HEADROOM = 0.10            # metres above the top of the head
POSES = [name for name in rig_poses.POSES if name not in ("t_pose", "a_pose")]  # the 10 hand poses
# Signing space tops out about the head, so arms_up (hands about 35 cm above it) does not set the
# frame: with it, the 16:9 figure was small (Aaron, 2026-11-28). It is still rendered and checked,
# and reported as outside the frame if it is, without failing the check.
OUTSIDE_SIGNING_SPACE = ("arms_up",)
FRAMING = [name for name in POSES if name not in OUTSIDE_SIGNING_SPACE]


def srgb_to_linear(c):
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


def clear_cameras_and_lights():
    for obj in [o for o in bpy.data.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj)


def backdrop(avatar_y):
    mat = bpy.data.materials.new("SC04_backdrop")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*srgb_to_linear(BACKDROP_SRGB), 1.0)
    emit.inputs["Strength"].default_value = 1.0
    out = nodes.new("ShaderNodeOutputMaterial")
    links.new(emit.outputs[0], out.inputs["Surface"])
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, avatar_y + BACKDROP_BEHIND, 1.5),
                                     rotation=(math.pi / 2, 0.0, 0.0))
    plane = bpy.context.active_object
    plane.name = "BACKDROP"
    plane.scale = (12.0, 8.0, 1.0)
    plane.data.materials.append(mat)
    plane.visible_shadow = False  # it casts nothing on the avatar either
    return plane


def light_rig(target):
    """Two big soft front lights at +-30 degrees and a top fill, aimed at the chest."""
    lights = []
    # 380 W each blew a palm facing the camera out to white under the Standard view (2026-11-28).
    for name, angle, watts in (("SC04_front_l", -30, 170), ("SC04_front_r", 30, 170)):
        a = math.radians(angle)
        place = target + Vector((2.6 * math.sin(a), -2.6 * math.cos(a), 0.35))
        lights.append((name, place, watts, 2.2))
    lights.append(("SC04_top", target + Vector((0.0, -0.8, 1.9)), 80, 2.5))
    for name, place, watts, size in lights:
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
        light.data.energy, light.data.size = watts, size
        light.data.color = (1.0, 0.985, 0.97)  # about 5600 K: neutral, so skin and backdrop stay true
        light.location = place
        light.rotation_euler = (target - place).to_track_quat("-Z", "Y").to_euler()
        bpy.context.scene.collection.objects.link(light)


def hand_points(rig):
    """World positions of every body vertex whose strongest bone is a hand or finger bone, at the
    rig's current pose (shape keys and armature evaluated; masks off so indices match)."""
    deps = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == rig]:
        # Only groups that are bones deform the skin; MPFB's helper groups (joint-l-hand, ...) do not.
        bones = {g.index: g.name for g in obj.vertex_groups if g.name in rig.pose.bones}
        groups = {i for i, n in bones.items() if any(w in n for w in cv.HAND_BONE_WORDS)}
        if not groups:
            continue
        chosen = []
        for v in obj.data.vertices:
            deform = [g for g in v.groups if g.group in bones]
            if deform:
                best = max(deform, key=lambda g: g.weight)
                if best.group in groups and best.weight > 0.5:
                    chosen.append(v.index)
        if not chosen:
            continue
        masks = [m for m in obj.modifiers if m.type == "MASK" and m.show_viewport]
        for m in masks:
            m.show_viewport = False
        deps.update()
        ev = obj.evaluated_get(deps)
        mesh = ev.to_mesh()
        mw = obj.matrix_world
        points += [mw @ mesh.vertices[i].co for i in chosen if i < len(mesh.vertices)]
        ev.to_mesh_clear()
        for m in masks:
            m.show_viewport = True
    deps.update()
    return points


def head_top(rig):
    return rig.matrix_world @ rig.pose.bones["head"].tail


def waist(rig):
    return rig.matrix_world @ rig.pose.bones["pelvis"].head


def signing_box(rig):
    """Bounds over all 10 poses: hands, the head plus headroom, and the waist."""
    lo, hi, nearest_y = Vector((1e9, 1e9, 1e9)), Vector((-1e9, -1e9, -1e9)), 1e9
    per_pose = {}
    for name in POSES:
        rig_poses.apply(rig, rig_poses.POSES[name])
        pts = hand_points(rig)
        if not pts:
            sys.exit("no hand vertices found: the body has no hand or finger vertex groups")
        per_pose[name] = pts
        if name not in FRAMING:
            continue
        for p in pts:
            lo = Vector(min(a, b) for a, b in zip(lo, p))
            hi = Vector(max(a, b) for a, b in zip(hi, p))
    rig_poses.reset(rig)
    top, low = head_top(rig), waist(rig)
    shoulders = [rig.matrix_world @ rig.pose.bones[f"upperarm_{s}"].head for s in ("l", "r")]
    hi.z = max(hi.z, top.z + HEADROOM)
    lo.z = min(lo.z, low.z)
    lo.x = min(lo.x, min(s.x for s in shoulders) - 0.12)
    hi.x = max(hi.x, max(s.x for s in shoulders) + 0.12)
    nearest_y = min(min(p.y for p in per_pose[name]) for name in FRAMING)
    return lo, hi, nearest_y, per_pose


def frame_camera(name, size, lo, hi, nearest_y):
    """A level camera looking along +Y at the box centre, far enough back that the box fits inside
    the frame less MARGIN on every side, measured at the box's nearest depth (the worst case)."""
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.scene.collection.objects.link(cam)
    cam.data.lens, cam.data.sensor_width, cam.data.sensor_fit = LENS, SENSOR, "AUTO"
    w, h = size
    long_half = math.atan(SENSOR / 2 / LENS)
    tan_w = math.tan(long_half) * (1 if w >= h else w / h)
    tan_h = math.tan(long_half) * (1 if h >= w else h / w)
    centre = (lo + hi) / 2
    half_w, half_h = (hi.x - lo.x) / 2, (hi.z - lo.z) / 2
    usable = 1 - 2 * MARGIN
    depth = max(half_w / (tan_w * usable), half_h / (tan_h * usable))
    cam.location = Vector((centre.x, nearest_y - depth, centre.z))
    cam.rotation_euler = (math.pi / 2, 0.0, 0.0)  # level, facing +Y: no keystone on the hands
    return cam


def check_signing_space(rig, cameras, per_pose):
    """Smallest distance (share of the frame) from any hand vertex to any frame edge, per pose and
    camera. Negative means outside the frame."""
    scene = bpy.context.scene
    result = {}
    for aspect, cam in cameras.items():
        scene.render.resolution_x, scene.render.resolution_y = ASPECTS[aspect]
        rows = {}
        for name, pts in per_pose.items():
            uv = [world_to_camera_view(scene, cam, p) for p in pts]
            u = [c.x for c in uv]
            v = [c.y for c in uv]
            edge = min(min(u), min(v), 1 - max(u), 1 - max(v))
            rows[name] = {"u": [round(min(u), 3), round(max(u), 3)], "v": [round(min(v), 3), round(max(v), 3)],
                          "edge_margin": round(edge, 3), "vertices": len(pts), "ok": edge >= PASS_MARGIN,
                          "signing_space": name in FRAMING}
        result[aspect] = rows
    return result


def render_settings(samples):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.render.film_transparent = False
    scene.render.resolution_percentage = 100
    scene.render.fps = cv.FPS
    # Standard, not AgX: the backdrop must come out at its stated sRGB colour.
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    world = bpy.data.worlds.new("SC04")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (*srgb_to_linear(BACKDROP_SRGB), 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.25
    scene.world = world


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--no-render", action="store_true", help="frame and check only")
    parser.add_argument("--poses", default="", help="comma-separated poses to render (default: all 10); "
                                                    "framing and the check always use all 10")
    parser.add_argument("--save", default="", help="save the built scene to this .blend (never the avatar file)")
    args = parser.parse_args(argv)
    cv.require_spec(args.id)
    started = time.time()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        sys.exit("no armature in the open file")
    rig.animation_data_clear()  # the pose comes from rig_poses only
    scene = bpy.context.scene

    clear_cameras_and_lights()
    lo, hi, nearest_y, per_pose = signing_box(rig)
    cameras = {a: frame_camera(f"CAM_sign_{a}", ASPECTS[a], lo, hi, nearest_y) for a in ASPECTS}
    backdrop(rig.matrix_world.translation.y)
    light_rig(Vector(((lo.x + hi.x) / 2, rig.matrix_world.translation.y, (lo.z + hi.z) / 2)))
    render_settings(args.samples)
    check = check_signing_space(rig, cameras, per_pose)
    failed = [f"{p} {a}" for a, rows in check.items() for p, r in rows.items() if not r["ok"] and p in FRAMING]
    outside = [f"{p} {a}" for a, rows in check.items() for p, r in rows.items() if not r["ok"] and p not in FRAMING]

    report = {"id": args.id, "poses": POSES, "box": {"lo": [round(v, 3) for v in lo], "hi": [round(v, 3) for v in hi],
                                                       "nearest_y": round(nearest_y, 3)},
              "cameras": {a: {"location": [round(v, 3) for v in c.location], "lens": LENS, "size": ASPECTS[a]}
                          for a, c in cameras.items()},
              "framing_poses": FRAMING, "check": check, "failed": failed, "pass": not failed,
              "outside_signing_space": outside, "setup_s": round(time.time() - started, 1)}

    if not args.no_render:
        t = time.time()
        for name in (args.poses.split(",") if args.poses else POSES):
            rig_poses.apply(rig, rig_poses.POSES[name])
            for aspect, cam in cameras.items():
                scene.camera = cam
                scene.render.resolution_x, scene.render.resolution_y = ASPECTS[aspect]
                scene.render.filepath = str(out / f"sign_{name}_{aspect}.png")
                bpy.ops.render.render(write_still=True)
        rig_poses.reset(rig)
        report["render_s"] = round(time.time() - t, 1)
        report["samples"] = args.samples
    if args.save:
        scene.camera = cameras["16x9"]
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save).resolve()), copy=True)
        report["saved"] = args.save
    report["total_s"] = round(time.time() - started, 1)
    (out / "sc04.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("SC04", json.dumps({k: report[k] for k in ("pass", "failed", "cameras", "total_s")}), flush=True)
    if not report["pass"]:
        sys.exit(1)  # a hand left the frame: C5 STOP IF, and asset QA in CI fails on it (B2)


if __name__ == "__main__":
    main()
