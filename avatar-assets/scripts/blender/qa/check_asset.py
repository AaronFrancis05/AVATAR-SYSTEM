"""Check a .blend or exported GLB against its spec (prompt S2). Exits non-zero on any failure.

    blender file.blend --background --python scripts/blender/qa/check_asset.py -- --id AV-01
    blender --background --python scripts/blender/qa/check_asset.py -- --id AV-01 --glb out.glb

Every check runs even after an earlier one fails. A readable table is printed and a JSON
report is written to renders/qa/<ID>.json. Scene-only signing-space checks live in scene_lib
(prompt C1) and physics checks in physics/ (PH series), because both need a built scene.
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import conventions as cv  # noqa: E402

try:
    import bpy
except ImportError:
    bpy = None

HAND_SIDES = ("left", "right")
FINGER_WORDS = ("thumb", "index", "middle", "ring", "pinky")


class Report:
    def __init__(self):
        self.rows = []

    def add(self, check, ok, detail=""):
        self.rows.append({"check": check, "result": "PASS" if ok else "FAIL", "detail": str(detail)})

    def skip(self, check, detail):
        self.rows.append({"check": check, "result": "SKIP", "detail": str(detail)})

    @property
    def failed(self):
        return [r for r in self.rows if r["result"] == "FAIL"]

    def show(self):
        width = max(len(r["check"]) for r in self.rows)
        for r in self.rows:
            print(f"{r['check']:<{width}}  {r['result']:<4}  {r['detail']}")
        print(f"{len(self.failed)} failed, {len(self.rows)} checks")


def meshes():
    return [o for o in bpy.data.objects if o.type == "MESH"]


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def lod_objects():
    """Map LOD number to mesh objects, using LOD<n> collections when they exist."""
    found = {}
    for coll in bpy.data.collections:
        if coll.name.startswith("LOD") and coll.name[3:].isdigit():
            found[int(coll.name[3:])] = [o for o in coll.all_objects if o.type == "MESH"]
    return found or {0: meshes()}


def world_bounds(objs):
    from mathutils import Vector

    points = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return tuple(min(p[i] for p in points) for i in range(3)), tuple(max(p[i] for p in points) for i in range(3))


def check_scale(report, spec):
    objs = meshes()
    if not objs:
        report.add("scale.objects", False, "no mesh objects in file")
        return
    low, high = world_bounds(objs)
    bad = [o.name for o in objs if any(abs(s - 1) > 1e-4 for s in o.scale) or any(abs(r) > 1e-4 for r in o.rotation_euler)]
    report.add("scale.transforms_applied", not bad, f"not applied: {bad}" if bad else "all applied")
    if spec["type"] != "avatar":
        return
    height = high[2] - low[2]
    lo, hi = cv.AVATAR_HEIGHT_RANGE
    report.add("scale.height", lo <= height <= hi, f"{height:.3f} m, allowed {lo}-{hi}")
    report.add("scale.feet_at_origin", abs(low[2]) < 0.01, f"lowest point z={low[2]:.3f}")
    centre = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2
    report.add("scale.centred", abs(centre[0]) < 0.1 and abs(centre[1]) < 0.15, f"centre x={centre[0]:.3f} y={centre[1]:.3f}")


def check_budgets(report, spec):
    for lod, objs in sorted(lod_objects().items()):
        limit = cv.LOD_TRI_BUDGET.get(lod, cv.LOD_TRI_BUDGET[0])
        if spec["type"] == "scene":
            limit = cv.SCENE_WEB_TRIS
        count = sum(triangles(o) for o in objs)
        report.add(f"budget.tris.LOD{lod}", count <= limit, f"{count} of {limit}")
        mats = {s.material.name for o in objs for s in o.material_slots if s.material}
        report.add(f"budget.materials.LOD{lod}", len(mats) <= cv.MAX_MATERIALS, f"{len(mats)} of {cv.MAX_MATERIALS}")
        size = cv.TEX_SIZE.get(lod, cv.TEX_SIZE[0])
        images = {n.image for o in objs for s in o.material_slots if s.material and s.material.node_tree
                  for n in s.material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
        big = [i.name for i in images if max(i.size) > size]
        report.add(f"budget.textures.LOD{lod}", not big, f"over {size}px: {big}" if big else f"{len(images)} within {size}px")


def check_naming(report, spec):
    if spec["type"] != "avatar":
        return
    names = {o.name.split(".")[0] for o in bpy.data.objects}
    missing = [n for n in cv.OBJECT_NAMES if n not in names]
    report.add("naming.objects", not missing, f"missing {missing}" if missing else "all present")


def body():
    return next((o for o in meshes() if o.name.split(".")[0] == "Body"), None)


def check_face(report, spec):
    if spec["type"] != "avatar":
        return
    mesh = body()
    keys = mesh.data.shape_keys.key_blocks if mesh and mesh.data.shape_keys else None
    if keys is None:
        report.add("face.shape_keys", False, "Body has no shape keys")
        return
    have = {k.name for k in keys}
    wanted = cv.arkit_names(spec)
    missing = [n for n in wanted if n not in have]
    report.add("face.arkit", not missing, f"missing {len(missing)}: {missing[:8]}" if missing else f"{len(wanted)} present")
    missing = [n for n in cv.VISEMES_15 if n not in have]
    report.add("face.visemes", not missing, f"missing {missing}" if missing else "15 present")
    # Head starts about 87% up the body. A face shape must not move anything below that.
    basis = keys[0]
    top = max(v.co.z for v in mesh.data.vertices)
    limit = top * 0.82
    leaking = []
    for key in keys[1:]:
        if key.name not in wanted and key.name not in cv.VISEMES_15:
            continue
        for a, b in zip(basis.data, key.data):
            if a.co.z < limit and (a.co - b.co).length > 1e-4:
                leaking.append(key.name)
                break
    report.add("face.head_only", not leaking, f"move vertices below the head: {leaking}" if leaking else "head only")


def hand_bones(armature, side):
    """Count finger bones per side, tolerating MPFB, Rigify and SMPL-X style names."""
    count = 0
    for bone in armature.data.bones:
        name = bone.name.lower()
        is_side = name.startswith(side) or name.endswith(("." + side[0], "_" + side[0])) or f"_{side}" in name
        if is_side and any(w in name for w in FINGER_WORDS):
            count += 1
    return count


def check_rig(report, spec):
    if spec["type"] != "avatar":
        return
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        report.add("rig.armature", False, "no armature")
        return
    arm = arms[0]
    report.add("rig.armature", True, f"{arm.name}, {len(arm.data.bones)} bones")
    for side in HAND_SIDES:
        count = hand_bones(arm, side)
        report.add(f"rig.hand_{side}", count == cv.BONES_PER_HAND, f"{count} of {cv.BONES_PER_HAND}")
    humanoid = spec.get("rig", {}).get("humanoid_map")
    report.add("rig.humanoid_map", bool(humanoid), "mapped" if humanoid else "spec rig.humanoid_map is empty (prompt A8)")
    mesh = body()
    if mesh is not None:
        zero = sum(1 for v in mesh.data.vertices if not any(g.weight > 0 for g in v.groups))
        report.add("rig.zero_weight_vertices", zero == 0, f"{zero} unweighted")


def action_curves(action):
    """F-curves of an action. Blender 5 keeps them in layers, strips and channel bags."""
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    curves = []
    for layer in action.layers:
        for strip in layer.strips:
            for slot in action.slots:
                bag = strip.channelbag(slot)
                if bag:
                    curves.extend(bag.fcurves)
    return curves


def check_animation(report):
    if not bpy.data.actions:
        report.skip("animation", "no actions in file")
        return
    for action in bpy.data.actions:
        start, end = action.frame_range
        curves = action_curves(action)
        if action.name.startswith("MO-IDLE"):
            bad = [c.data_path for c in curves if abs(c.evaluate(start) - c.evaluate(end)) > 1e-3]
            report.add(f"animation.loop.{action.name}", not bad, f"{len(bad)} channels differ" if bad else "seamless")
        stray = [c.data_path for c in curves for k in c.keyframe_points if not start <= k.co.x <= end]
        report.add(f"animation.range.{action.name}", not stray, f"{len(stray)} keys outside" if stray else f"{start:.0f}-{end:.0f}")
    fps = bpy.context.scene.render.fps
    report.add("animation.fps", fps == cv.FPS, f"{fps} fps")


def check_licence(report, asset_id):
    path = cv.repo_root() / "assets" / "LICENSES.yaml"
    entries = cv._parse_spec(path.read_text(encoding="utf-8")) if path.exists() else {}
    entry = entries.get(asset_id)
    fields = ("source", "licence", "author", "date")
    missing = fields if not entry else [f for f in fields if not entry.get(f)]
    report.add("licence.entry", not missing, f"missing {list(missing)} for {asset_id}" if missing else entry["licence"])


def check_render(report):
    scene = bpy.context.scene
    if scene.camera is None:
        data = bpy.data.cameras.new("QACam")
        cam = bpy.data.objects.new("QACam", data)
        scene.collection.objects.link(cam)
        cam.location = (0, -4, 1.2)
        cam.rotation_euler = (1.5708, 0, 0)
        scene.camera = cam
    engines = [i.identifier for i in scene.render.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next((e for e in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE") if e in engines), scene.render.engine)
    scene.render.resolution_x, scene.render.resolution_y = 160, 90
    scene.render.image_settings.file_format = "PNG"
    scene.frame_start, scene.frame_end = 1, 5
    with tempfile.TemporaryDirectory() as tmp:
        scene.render.filepath = os.path.join(tmp, "f_")
        try:
            bpy.ops.render.render(animation=True)
            frames = len(os.listdir(tmp))
            report.add("render.smoke", frames == 5, f"{frames} of 5 frames, {scene.render.engine}")
        except RuntimeError as err:
            report.add("render.smoke", False, err)


def read_glb_json(path):
    with open(path, "rb") as f:
        magic, _, _ = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF":
            raise ValueError("not a GLB file")
        length, kind = struct.unpack("<I4s", f.read(8))
        if kind != b"JSON":
            raise ValueError("first GLB chunk is not JSON")
        return json.loads(f.read(length))


def find_tool(name):
    local = cv.repo_root().parent / "node_modules" / ".bin" / name
    for candidate in (shutil.which(name), f"{local}.cmd", str(local)):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def run_validator(path):
    """Run the Khronos validator through the repo wrapper; None when it cannot run."""
    root = cv.repo_root().parent
    script = root / "tools" / "blender" / "validate-gltf.mjs"
    node = shutil.which("node")
    if not node or not (root / "node_modules" / "gltf-validator").exists():
        return None
    return subprocess.run([node, str(script), str(path)], capture_output=True, text=True, cwd=root)


def check_glb(report, path, spec):
    size_mb = os.path.getsize(path) / 1e6
    name = os.path.basename(path)
    lod = next((n for n in (0, 1, 2) if f"_LOD{n}" in name), None)
    limit = cv.SCENE_WEB_MB if spec["type"] == "scene" else cv.LOD_FILE_MB.get(lod)
    if limit:
        report.add("glb.size", size_mb <= limit, f"{size_mb:.2f} MB of {limit}")
    else:
        report.skip("glb.size", f"{size_mb:.2f} MB, no limit for this file")
    try:
        doc = read_glb_json(path)
        report.add("glb.parse", True, "header and JSON chunk read")
    except (ValueError, struct.error, json.JSONDecodeError) as err:
        report.add("glb.parse", False, err)
        return
    # The exported file is the truth for budgets: an avatar .blend still holds MakeHuman's helper
    # geometry and the skin under the outfit, which the export removes.
    accessors = doc.get("accessors", [])
    tris = sum(accessors[p["indices"]]["count"] // 3 if "indices" in p else accessors[p["attributes"]["POSITION"]]["count"] // 3
               for m in doc.get("meshes", []) for p in m.get("primitives", []))
    budget = cv.SCENE_WEB_TRIS if spec["type"] == "scene" else cv.LOD_TRI_BUDGET.get(lod)
    if budget:
        report.add("glb.tris", tris <= budget, f"{tris} of {budget}")
    else:
        report.skip("glb.tris", f"{tris}, no budget for this file")
    report.add("glb.materials", len(doc.get("materials", [])) <= cv.MAX_MATERIALS,
               f"{len(doc.get('materials', []))} of {cv.MAX_MATERIALS}")
    done = run_validator(path)
    if done is None:
        report.skip("glb.validator", "needs node and `pnpm install` at the repo root")
        return
    report.add("glb.validator", done.returncode == 0, (done.stdout or done.stderr).strip()[:200])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Check an asset against its spec")
    parser.add_argument("--id", required=True, help="asset ID, e.g. AV-01")
    parser.add_argument("--glb", help="check an exported GLB instead of the open .blend")
    parser.add_argument("--specs", help="alternative specs folder")
    parser.add_argument("--report-dir", help="alternative report folder")
    parser.add_argument("--no-render", action="store_true", help="skip the 5-frame smoke render")
    args = parser.parse_args(argv)

    spec = cv.require_spec(args.id, args.specs)
    report = Report()
    check_licence(report, args.id)
    if args.glb:
        check_glb(report, args.glb, spec)
    else:
        if bpy is None:
            sys.exit("Checking a .blend needs Blender: blender file.blend --background --python check_asset.py -- --id ID")
        check_scale(report, spec)
        check_budgets(report, spec)
        check_naming(report, spec)
        check_face(report, spec)
        check_rig(report, spec)
        check_animation(report)
        if args.no_render:
            report.skip("render.smoke", "--no-render")
        else:
            check_render(report)

    report.show()
    out = Path(args.report_dir or cv.repo_root() / "renders" / "qa")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.id}.json").write_text(json.dumps({"id": args.id, "failed": len(report.failed), "checks": report.rows}, indent=2), encoding="utf-8")
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
