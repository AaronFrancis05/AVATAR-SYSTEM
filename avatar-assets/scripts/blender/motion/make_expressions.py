"""M4: facial expression presets MO-FACE-* from specs/expressions.yaml (prompt M4).

    blender AV-01_Amara.blend --background --python scripts/blender/motion/make_expressions.py -- --id AV-01
    ... -- --id AV-02 --render <dir>     # face stills for the contact sheet (run on Modal)

Checks the recipe against the open avatar, measures how far each expression moves the mouth,
and writes one action per expression to assets/motion/master/expressions.blend. The same recipe
runs on every avatar: the keys are the shared ARKit names. The avatar file is never saved.

M4 STOP IF, measured: the lips are every Body vertex that a lip-shaping viseme (LIP_VISEMES)
moves further than LIP_VERTEX_MM. An expression's always-on `face` part at full strength must move
none of them further than the spec's `mouth_limit_mm`, so a viseme on top keeps its shape. Also
reported, not gated: the wider area any viseme moves at all (MOUTH_VERTEX_MM), which reaches up
to eye level, so a brow raise shows there without touching the lips. The `mouth_when_silent`
part is measured and reported too: the player turns it off while the avatar speaks.

An action keys the `face` part at full weight on frame 1, on every mesh that has the key (body,
brows, lashes); strength is the action's influence in the NLA. The `mouth_when_silent` part is
runtime-only and is not in the actions.

--render: face stills per expression at strength 0.5 and 1.0 (with the silent mouth part, as a
listener sees it) and at 1.0 saying "aa" (face part plus the viseme, as while speaking).
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "avatars"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import make_idle  # noqa: E402

MOUTH_VERTEX_MM = 0.5   # any viseme moving a vertex this far: the wider area, reported only
LIP_VISEMES = ("PP", "ou", "oh", "E")  # lips closed, rounded and spread
LIP_VERTEX_MM = 4.0     # one of those moving a vertex this far makes it part of the lips
SPEAKING_VISEME = "aa"  # the open vowel shown in the "while speaking" still
PARTS = ("face", "mouth_when_silent")


def recipe():
    """specs/expressions.yaml, with empty parts as empty maps (the specs reader returns '{}')."""
    spec = cv.read_yaml(cv.repo_root() / "specs" / "expressions.yaml")
    out = {}
    for name, entry in spec["expressions"].items():
        parts = {}
        for part in PARTS:
            value = entry.get(part, {})
            if isinstance(value, str):
                if value.strip() != "{}":
                    sys.exit(f"expressions.yaml: {name}.{part} is not a map: {value!r}")
                value = {}
            parts[part] = {k: float(w) for k, w in value.items()}
        out[name] = parts
    return float(spec["mouth_limit_mm"]), out


def visemes():
    return list(cv.read_yaml(cv.repo_root() / "specs" / "visemes.yaml")["visemes"])


def keyed_meshes():
    return [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys]


def deltas(body, names):
    """Each named key's offset from the basis on the Body, in millimetres, as (vertices, 3)."""
    blocks = body.data.shape_keys.key_blocks
    count = len(body.data.vertices)

    def coords(block):
        flat = np.empty(count * 3, dtype=np.float64)
        block.data.foreach_get("co", flat)
        return flat.reshape(count, 3)

    out = {}
    for name in names:
        block = blocks[name]
        out[name] = (coords(block) - coords(block.relative_key)) * 1000.0
    return out


def measure(limit, expressions):
    body = bpy.data.objects["Body"]
    blocks = body.data.shape_keys.key_blocks
    used = sorted({k for e in expressions.values() for p in e.values() for k in p})
    missing = [k for k in used + visemes() if k not in blocks]
    if missing:
        sys.exit(f"the Body lacks shape keys the recipe or visemes use: {missing}")
    d = deltas(body, used + visemes())
    mouth = np.max([np.linalg.norm(d[v], axis=1) for v in visemes()], axis=0) > MOUTH_VERTEX_MM
    lips = np.max([np.linalg.norm(d[v], axis=1) for v in LIP_VISEMES], axis=0) > LIP_VERTEX_MM
    report = {"lip_vertices": int(lips.sum()), "lip_vertex_mm": LIP_VERTEX_MM, "lip_visemes": list(LIP_VISEMES),
              "mouth_area_vertices": int(mouth.sum()), "mouth_area_vertex_mm": MOUTH_VERTEX_MM, "limit_mm": limit,
              # How many of the recipe's keys each mesh carries (brows and lashes move with the face).
              "recipe_keys_per_mesh": {o.name: sum(k in o.data.shape_keys.key_blocks for k in used) for o in keyed_meshes()},
              "expressions": {}}
    for name, parts in expressions.items():
        row = {}
        for part, weights in parts.items():
            if not weights:
                row[part] = {"lips_max_mm": 0.0, "lips_p95_mm": 0.0, "mouth_area_max_mm": 0.0, "moves_max_mm": 0.0}
                continue
            total = sum(w * d[k] for k, w in weights.items())
            size = np.linalg.norm(total, axis=1)
            row[part] = {"lips_max_mm": round(float(size[lips].max()), 3),
                         "lips_p95_mm": round(float(np.percentile(size[lips], 95)), 3),
                         "mouth_area_max_mm": round(float(size[mouth].max()), 3),
                         "moves_max_mm": round(float(size.max()), 2)}
        row["failures"] = (["the face part moves the lips more than the limit"]
                           if row["face"]["lips_max_mm"] > limit else [])
        report["expressions"][name] = row
    return report


def build(expressions):
    """One action per expression: the face part at full weight on frame 1, on every mesh with the key."""
    actions = []
    for name, parts in expressions.items():
        action_name = f"MO-FACE-{name.upper()}"
        old = bpy.data.actions.get(action_name)
        if old:
            bpy.data.actions.remove(old)
        action = bpy.data.actions.new(action_name)
        action.use_fake_user = True
        for obj in keyed_meshes():
            blocks = obj.data.shape_keys.key_blocks
            here = {k: w for k, w in parts["face"].items() if k in blocks}
            if not here:
                continue
            # One slot per mesh, made here: the face keys sit on the body, brows and lashes.
            data = obj.data.shape_keys.animation_data or obj.data.shape_keys.animation_data_create()
            data.action = action
            if hasattr(action, "slots"):
                data.action_slot = action.slots.new(id_type="KEY", name=obj.name)
            for key, weight in here.items():
                block = blocks[key]
                before = block.value
                block.value = weight
                block.keyframe_insert("value", frame=1)
                block.value = before
            obj.data.shape_keys.animation_data.action = None
        actions.append(action)
    return actions


def set_face(weights, keys):
    """Put every listed key on every mesh to its weight (0 when not given)."""
    for obj in keyed_meshes():
        blocks = obj.data.shape_keys.key_blocks
        for key in keys:
            if key in blocks:
                blocks[key].value = weights.get(key, 0.0)


def render(avatar_id, expressions, folder):
    """Face stills: each expression at 0.5 and 1.0 silent, and at 1.0 saying "aa"."""
    folder.mkdir(parents=True, exist_ok=True)
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            obj.hide_viewport = False
    scene, camera = make_idle.stage()
    scene.eevee.taa_render_samples = 32
    scene.render.resolution_x, scene.render.resolution_y = 480, 600
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    if rig.animation_data:
        rig.animation_data.action = None
    rig_poses_reset(rig)
    head = rig.matrix_world @ rig.pose.bones["head"].head
    face = head + Vector((0.0, -0.06, 0.07))  # between the eyes and the mouth, at rest
    camera.data.lens = 85
    camera.location = face + Vector((0.0, -0.95, 0.0))
    camera.rotation_euler = (face - camera.location).to_track_quat("-Z", "Y").to_euler()
    keys = sorted({k for e in expressions.values() for p in e.values() for k in p} | set(visemes()))
    shots = []
    for name, parts in expressions.items():
        for label, strength, speaking in (("0.5", 0.5, False), ("1.0", 1.0, False), ("1.0_aa", 1.0, True)):
            weights = {k: w * strength for k, w in parts["face"].items()}
            if speaking:
                weights[SPEAKING_VISEME] = 1.0
            else:
                for k, w in parts["mouth_when_silent"].items():
                    weights[k] = weights.get(k, 0.0) + w * strength
            set_face(weights, keys)
            path = folder / f"{avatar_id}_{name}_{label}.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            shots.append(path.name)
    set_face({}, keys)
    return shots


def rig_poses_reset(rig):
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    bpy.context.view_layer.update()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="the avatar to check and build on")
    parser.add_argument("--render", help="folder for the face stills")
    parser.add_argument("--out", help="where to write the actions (default assets/motion/master/expressions.blend)")
    args = parser.parse_args(argv)
    cv.require_spec(args.id)
    limit, expressions = recipe()
    report = {"id": args.id, **measure(limit, expressions)}
    failed = {n: r["failures"] for n, r in report["expressions"].items() if r["failures"]}
    if not failed:
        actions = build(expressions)
        out = Path(args.out) if args.out else cv.repo_root() / "assets" / "motion" / "master" / "expressions.blend"
        out.parent.mkdir(parents=True, exist_ok=True)
        bpy.data.libraries.write(str(out), set(actions), fake_user=True, compress=True)
        report["written"] = str(out)
        report["actions"] = {a.name: len(a.slots) if hasattr(a, "slots") else None for a in actions}
    print("EXPRESSIONS " + json.dumps(report), flush=True)
    if failed:
        sys.exit(f"expressions move the mouth, nothing written: {failed}")
    if args.render:
        report["stills"] = render(args.id, expressions, Path(args.render))
        print("STILLS " + json.dumps(report["stills"]), flush=True)


if __name__ == "__main__":
    main()
