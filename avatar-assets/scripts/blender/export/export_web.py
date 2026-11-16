"""Export an avatar or scene to GLB (and VRM) per LOD, compress, validate (prompt S3).

    blender file.blend --background --python scripts/blender/export/export_web.py -- --id AV-01

Uses LOD<n> collections when they exist, otherwise exports everything as LOD0. Stops with a
clear message when a spec asks for VRM and the VRM add-on is missing.

Avatars are prepared in memory first (prompt A9; the file is never saved from here), because
Blender applies no modifier to a mesh that has shape keys: vertices a Mask modifier hides
(MakeHuman's helper geometry, skin under the outfit) are deleted, shape keys with a fixed value
(MPFB's body and face shaping, the outfit fit) are folded into the base shape, and the rig is
put at rest with every runtime key at zero. An avatar file carries no animation; clips ship in
the motion set. Subdivision is not applied, as before.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
import conventions as cv  # noqa: E402
from check_asset import find_tool, read_glb_json, run_validator  # noqa: E402

try:
    import bmesh
    import bpy
    import numpy as np
except ImportError:
    bpy = None


def asset_folder(spec):
    kind = "avatars" if spec["type"] == "avatar" else "scenes"
    root = cv.repo_root() / "assets" / kind
    matches = sorted(root.glob(f"{spec['id']}_*")) if root.exists() else []
    return matches[0] if matches else root / f"{spec['id']}_{spec['name']}"


def lod_collections():
    found = {}
    for coll in bpy.data.collections:
        if coll.name.startswith("LOD") and coll.name[3:].isdigit():
            found[int(coll.name[3:])] = coll
    return found


def select_for(coll):
    """Select the LOD's meshes plus every armature, so skinning survives the export."""
    bpy.ops.object.select_all(action="DESELECT")
    objs = list(coll.all_objects) if coll else list(bpy.context.scene.objects)
    objs += [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for obj in objs:
        if obj.name in bpy.context.view_layer.objects:
            obj.select_set(True)


def key_coords(key):
    flat = np.empty(len(key.data) * 3)
    key.data.foreach_get("co", flat)
    return flat.reshape(-1, 3)


def strip_masked(obj):
    """Delete the vertices the object's Mask modifiers hide and drop the modifiers. A face goes
    with any of its vertices, as in the modifier. Stops if a shape key changes on a kept vertex."""
    masks = [m for m in obj.modifiers if m.type == "MASK"]
    if not masks:
        return 0
    mesh = obj.data
    keep = np.ones(len(mesh.vertices), dtype=bool)
    for mask in masks:
        if mask.mode != "VERTEX_GROUP" or mask.vertex_group not in obj.vertex_groups:
            sys.exit(f"{obj.name}: Mask modifier {mask.name!r} is not a vertex-group mask; cannot export it")
        index = obj.vertex_groups[mask.vertex_group].index
        inside = np.array([any(g.group == index and g.weight > mask.threshold for g in v.groups)
                           for v in mesh.vertices])
        keep &= ~inside if mask.invert_vertex_group else inside
    blocks = mesh.shape_keys.key_blocks if mesh.shape_keys else []
    before = {k.name: key_coords(k)[keep] for k in blocks}
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep[v.index]], context="VERTS")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    blocks = mesh.shape_keys.key_blocks if mesh.shape_keys else []
    if {k.name for k in blocks} != set(before):
        sys.exit(f"{obj.name}: shape keys were lost when the masked vertices were deleted")
    for key in blocks:
        after = key_coords(key)
        if after.shape != before[key.name].shape or np.abs(after - before[key.name]).max() > 1e-6:
            sys.exit(f"{obj.name}: shape key {key.name!r} changed when the masked vertices were deleted")
    for mask in masks:
        obj.modifiers.remove(mask)
    return int((~keep).sum())


def fold_fixed_keys(obj):
    """Add every non-runtime shape key, at its value, into the base shape and remove it."""
    mesh = obj.data
    if not mesh.shape_keys:
        return []
    blocks = mesh.shape_keys.key_blocks
    basis = blocks[0]
    fixed = [k for k in blocks[1:] if not cv.is_runtime_key(k.name)]
    if not fixed:
        return []
    base = key_coords(basis)
    offset = np.zeros_like(base)
    for key in fixed:
        if key.relative_key != basis or key.vertex_group:
            sys.exit(f"{obj.name}: shape key {key.name!r} is not a plain key on the Basis; cannot fold it")
        if not key.mute:
            offset += key.value * (key_coords(key) - base)
    names = [k.name for k in fixed]
    for key in fixed:
        key.driver_remove("value")
        obj.shape_key_remove(key)
    for key in mesh.shape_keys.key_blocks:
        key.data.foreach_set("co", (key_coords(key) + offset).ravel())
    mesh.vertices.foreach_set("co", (base + offset).ravel())
    mesh.update()
    return names


def smooth_neckline(obj, depth=0.09, iterations=6, factor=0.5, rings=2):
    """Smooth the step where the shirt's neckband meets the shirt. The band ends in a lip that
    faces down, sharp once Subdivision is dropped; lit from above it reads as a dark ring (seen in
    the player at LOD0, 2026-11-16). Moves the lip and its neighbours toward their neighbours and
    every shape key by the same amount, so the corrective shapes are unchanged. Returns the number
    of downward-facing vertices before and after."""
    mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    normals = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("normal", normals)
    normals = normals.reshape(-1, 3)
    top = co[:, 2].max()
    band = co[:, 2] > top - depth
    centre = co[band].mean(axis=0)[:2]
    near = band & (np.hypot(*(co[:, :2] - centre).T) < 0.16)

    def facing_down(n):
        return near & (n[:, 2] < -0.3)

    lip = facing_down(normals)
    if not lip.any():
        return 0, 0
    edges = np.empty(len(mesh.edges) * 2, dtype=np.int64)
    mesh.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    moving = lip.copy()
    for _ in range(rings):  # the lip and the rings of vertices round it
        grown = moving.copy()
        grown[edges[moving[edges[:, 0]], 1]] = True
        grown[edges[moving[edges[:, 1]], 0]] = True
        moving = grown & band
    count = np.bincount(edges.ravel(), minlength=len(co)).astype(float)
    smoothed = co.copy()
    for _ in range(iterations):
        total = np.zeros_like(smoothed)
        np.add.at(total, edges[:, 0], smoothed[edges[:, 1]])
        np.add.at(total, edges[:, 1], smoothed[edges[:, 0]])
        mean = total / np.maximum(count, 1)[:, None]
        smoothed[moving] += factor * (mean[moving] - smoothed[moving])
    _NECKLINE_MOVE[obj.name] = smoothed - co
    shift_shape(obj, _NECKLINE_MOVE[obj.name])
    after = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("normal", after)
    return int(lip.sum()), int(facing_down(after.reshape(-1, 3)).sum())


_NECKLINE_MOVE = {}  # what smooth_neckline moved, so the lower LODs can start from the unsmoothed shirt


def shift_shape(obj, delta):
    """Move the base shape and every shape key by `delta` (one row per vertex)."""
    mesh = obj.data
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    for key in (mesh.shape_keys.key_blocks if mesh.shape_keys else []):
        key.data.foreach_set("co", (key_coords(key) + delta).ravel())
    mesh.vertices.foreach_set("co", co + delta.ravel())
    mesh.update()


def prepare_avatar():
    """Make every mesh in the open file export what is seen. Returns a per-mesh report."""
    for rig in [o for o in bpy.data.objects if o.type == "ARMATURE"]:
        if rig.animation_data:
            rig.animation_data.action = None
        for bone in rig.pose.bones:
            bone.matrix_basis.identity()
    report = {}
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        other = [m.name for m in obj.modifiers if m.type not in ("ARMATURE", "MASK", "SUBSURF")]
        if other:
            sys.exit(f"{obj.name}: modifiers {other} would be dropped by the export; handle them first")
        keys = obj.data.shape_keys
        if keys and keys.animation_data:
            keys.animation_data.action = None
        removed = strip_masked(obj)
        folded = fold_fixed_keys(obj)
        for modifier in [m for m in obj.modifiers if m.type == "SUBSURF"]:
            obj.modifiers.remove(modifier)
        report[obj.name] = {"vertices": len(obj.data.vertices), "masked_vertices_removed": removed,
                            "fixed_keys_folded": len(folded)}
        if obj.name == "Top":
            report[obj.name]["neckline_down_facing_before_after"] = smooth_neckline(obj)
    bpy.context.view_layer.update()
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys]:
        for key in obj.data.shape_keys.key_blocks[1:]:
            if abs(key.value) > 1e-6:
                key.value = 0.0  # a driven key ignores this, and is caught below
        bpy.context.view_layer.update()
        live = [k.name for k in obj.data.shape_keys.key_blocks[1:] if abs(k.value) > 1e-6]
        if live:
            sys.exit(f"{obj.name}: shape keys {live} are not zero at rest; the file would ship them switched on")
        obj.data.calc_loop_triangles()
        report[obj.name]["triangles"] = len(obj.data.loop_triangles)
        report[obj.name]["runtime_keys"] = len(obj.data.shape_keys.key_blocks) - 1
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and "triangles" not in report[o.name]]:
        obj.data.calc_loop_triangles()
        report[obj.name]["triangles"] = len(obj.data.loop_triangles)
        report[obj.name]["runtime_keys"] = 0
    return report


def mesh_objects():
    return [o for o in bpy.data.objects if o.type == "MESH"]


def triangle_counts():
    counts = {}
    for obj in mesh_objects():
        obj.data.calc_loop_triangles()
        counts[obj.name] = len(obj.data.loop_triangles)
    return counts


def key_reach(obj):
    """Largest distance each shape key moves a vertex (m)."""
    blocks = obj.data.shape_keys.key_blocks if obj.data.shape_keys else []
    if not blocks:
        return {}
    base = key_coords(blocks[0])
    return {k.name: float(np.linalg.norm(key_coords(k) - base, axis=1).max()) for k in blocks[1:]}


def lod_regions(obj):
    """Vertex masks of `obj`: face (moved by a face shape or viseme, or in LOD_FACE_GROUPS), hands (on hand or finger
    bones), rest. Only the Body has a face and hands; teeth, tongue and eyes are all `rest`,
    though face shapes move them, or their 9,600 triangles would never be reduced."""
    mesh = obj.data
    count = len(mesh.vertices)
    face, hands = np.zeros(count, dtype=bool), np.zeros(count, dtype=bool)
    if obj.name != "Body":
        return {"face": face, "hands": hands, "rest": ~face}
    blocks = mesh.shape_keys.key_blocks if mesh.shape_keys else []
    if blocks:
        base = key_coords(blocks[0])
        for key in blocks[1:]:
            if not key.name.startswith(cv.CORRECTIVE_PREFIX):
                face |= np.linalg.norm(key_coords(key) - base, axis=1) > 1e-4
    names = {g.index: g.name.split("_")[0] for g in obj.vertex_groups}
    extra = {g.index for g in obj.vertex_groups if g.name in cv.LOD_FACE_GROUPS}
    for v in mesh.vertices:
        hands[v.index] = sum(e.weight for e in v.groups if names[e.group] in cv.HAND_BONE_WORDS) > 0.3
        if any(e.group in extra and e.weight > 0.5 for e in v.groups):
            face[v.index] = True
    hands &= ~face
    return {"face": face, "hands": hands, "rest": ~(face | hands)}


def decimate_region(obj, mask, ratio):
    """Collapse edges among the vertices `mask` selects down to `ratio` of their faces. Edit-mode
    decimate, because it keeps shape keys and bone weights (the modifier cannot be applied to a
    mesh with shape keys). Faces that straddle two regions are left alone."""
    mesh = obj.data
    if ratio >= 0.999 or mask.sum() < 4:
        return
    mesh.vertices.foreach_set("select", mask)
    mesh.vertices.foreach_set("hide", np.zeros(len(mask), dtype=bool))
    mesh.edges.foreach_set("select", [bool(mask[e.vertices[0]] and mask[e.vertices[1]]) for e in mesh.edges])
    mesh.polygons.foreach_set("select", [bool(all(mask[v] for v in p.vertices)) for p in mesh.polygons])
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.decimate(ratio=ratio, use_symmetry=True, symmetry_axis="X")
    bpy.ops.object.mode_set(mode="OBJECT")


def reduce_to_lod(lod, previous):
    """Decimate every mesh in place from the previous LOD's state to this one (conventions.LOD_KEEP)."""
    def keep(level, obj, region):  # a mesh named in LOD_KEEP has its own share in place of `rest`
        if not level:
            return 1.0
        shares = cv.LOD_KEEP[level]
        return shares.get(obj.name, shares["rest"]) if region == "rest" else shares[region]

    for obj in mesh_objects():
        if obj.name in _NECKLINE_MOVE:  # decimating the smoothed neckband dents it (seen at LOD1);
            shift_shape(obj, -_NECKLINE_MOVE.pop(obj.name))  # unsmoothed, the band collapses flat
        for region in ("face", "hands", "rest"):  # masks are re-read: decimating renumbers vertices
            ratio = min(1.0, keep(lod, obj, region) / keep(previous, obj, region))
            decimate_region(obj, lod_regions(obj)[region], ratio)
    for image in bpy.data.images:  # in memory only; the texture files are untouched
        size = cv.TEX_SIZE[lod]
        if image.source == "FILE" and max(image.size) > size:
            scale = size / max(image.size)
            image.scale(max(1, round(image.size[0] * scale)), max(1, round(image.size[1] * scale)))


def export_glb(path, coll, avatar=False, morph_normals=True):
    select_for(coll)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_apply=not avatar,
        export_yup=True, export_morph=True, export_morph_normal=morph_normals, export_skins=True,
        export_animations=not avatar,
    )


# An avatar's meshes are found by name and its LODs are made on purpose, so the optimiser may
# compress but not merge, flatten or simplify.
AVATAR_OPTIMISE = ("--simplify", "false", "--join", "false", "--flatten", "false", "--instance", "false",
                   "--palette", "false")


def optimise(path, avatar=False, lod=0):
    """Run gltf-transform when available; returns a note for the manifest.

    An avatar's textures are cut to the LOD's size (conventions.TEX_SIZE) and, without ktx,
    stored as WebP: as PNG they were 26 of an LOD0 file's 27.6 MB.
    """
    tool = find_tool("gltf-transform")
    if not tool:
        return "skipped: gltf-transform not found"
    # KTX-Software is a separate install
    textures = "ktx2" if shutil.which("ktx") else "webp" if avatar else "false"
    extra = (*AVATAR_OPTIMISE, "--texture-size", str(cv.TEX_SIZE.get(lod, cv.TEX_SIZE[0]))) if avatar else ()
    done = subprocess.run([tool, "optimize", str(path), str(path), "--compress", "meshopt", "--texture-compress", textures,
                           *extra],
                          capture_output=True, text=True, shell=tool.endswith(".cmd"))
    label = {"ktx2": "meshopt+ktx2", "webp": "meshopt+webp: ktx not installed"}.get(textures, "meshopt only: ktx not installed")
    return label if done.returncode == 0 else f"failed: {done.stderr.strip()[:200]}"


def validate(path):
    done = run_validator(path)
    if done is None:
        return "skipped: needs node and `pnpm install` at the repo root"
    return (done.stdout or done.stderr).strip()[:400]


def describe(path):
    """Read counts straight from the exported file, not the scene."""
    doc = read_glb_json(path)
    accessors = doc.get("accessors", [])
    tris, shape_keys, per_mesh = 0, set(), []
    for mesh in doc.get("meshes", []):
        shape_keys.update(mesh.get("extras", {}).get("targetNames", []))
        count = 0
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                count += accessors[prim["indices"]]["count"] // 3
            else:
                count += accessors[prim["attributes"]["POSITION"]]["count"] // 3
        per_mesh.append(count)
        tris += count
    return {
        "file": path.name, "size_bytes": os.path.getsize(path), "triangles": tris,
        "meshes": {n["name"]: per_mesh[n["mesh"]] for n in doc.get("nodes", []) if "mesh" in n},
        "materials": len(doc.get("materials", [])), "shape_keys": sorted(shape_keys),
        "animations": [a.get("name", "") for a in doc.get("animations", [])],
    }


def check_matches(entry, coll):
    """The file must hold exactly the meshes in memory: same names, same triangle counts."""
    names = [o.name for o in (coll.all_objects if coll else bpy.data.objects) if o.type == "MESH"]
    counts = triangle_counts()
    wanted = {n: counts[n] for n in names}
    if entry["meshes"] != wanted:
        sys.exit(f"{entry['file']}: exported meshes {entry['meshes']} differ from the prepared ones {wanted}")


def export_vrm(path):
    """Write a VRM with its shape keys as sparse accessors (glTF core): each key stores only the
    vertices it moves. Dense, the 95 keys and their normals were 29 of LOD0's 57.8 MB. The add-on
    keeps this behind its advanced preferences because UniVRM 0.115 misread one index type; the
    add-on fixed that in 2.20.23 (December 2023, add-on issue 381) and this project runs 4.10.4."""
    if not hasattr(bpy.ops, "export_scene") or not hasattr(bpy.ops.export_scene, "vrm"):
        sys.exit("The spec asks for VRM but the VRM add-on is not enabled in this Blender.")
    # The exporter reads these from the operator's own properties, not the add-on preferences.
    bpy.ops.export_scene.vrm(filepath=str(path), enable_advanced_preferences=True, export_try_sparse_sk=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Export an asset for the web")
    parser.add_argument("--id", required=True)
    parser.add_argument("--specs", help="alternative specs folder")
    parser.add_argument("--out", help="alternative output folder")
    parser.add_argument("--no-morph-normals", action="store_true",
                        help="leave normals out of the shape keys (smaller file, half the GPU memory per key)")
    args = parser.parse_args(argv)
    if bpy is None:
        sys.exit("Run inside Blender: blender file.blend --background --python export_web.py -- --id ID")

    spec = cv.require_spec(args.id, args.specs)
    out = Path(args.out) if args.out else asset_folder(spec) / "export"
    avatar = spec["type"] == "avatar"
    prepared = prepare_avatar() if avatar else None
    lods = lod_collections()
    in_memory = avatar and not lods  # no LOD collections: each LOD is decimated from the one before
    if not lods:
        lods = {n: None for n in ((0, *sorted(cv.LOD_KEEP)) if avatar else (0,))}
    wants_vrm = avatar and spec.get("rig", {}).get("vrm_humanoid")
    reach0 = key_reach(bpy.data.objects["Body"]) if in_memory else {}
    files, previous = [], 0
    for lod, coll in sorted(lods.items()):
        if in_memory and lod:
            reduce_to_lod(lod, previous)
            previous = lod
        path = out / f"{asset_folder(spec).name}_LOD{lod}.glb"
        export_glb(path, coll, avatar, not args.no_morph_normals)
        if avatar:
            check_matches(describe(path), coll)
        note = optimise(path, avatar, lod)
        entry = describe(path)
        if avatar:
            check_matches(entry, coll)
        entry.update(lod=lod, optimise=note, validator=validate(path))
        if in_memory:
            reach = key_reach(bpy.data.objects["Body"])
            entry["body_keys_within_5pct_of_lod0"] = f"{sum(1 for n, r in reach0.items() if r > 1e-6 and abs(reach[n] / r - 1) <= 0.05)} of {sum(1 for r in reach0.values() if r > 1e-6)}"
            entry["budget"] = f"{entry['triangles']} of {cv.LOD_TRI_BUDGET[lod]} triangles"
            if entry["triangles"] > cv.LOD_TRI_BUDGET[lod]:
                sys.exit(f"LOD{lod}: {entry['budget']}; lower conventions.LOD_KEEP")
        files.append(entry)
        if wants_vrm and (in_memory or lod == max(lods)):
            vrm = out / (f"{asset_folder(spec).name}_LOD{lod}.vrm" if in_memory else f"{asset_folder(spec).name}.vrm")
            export_vrm(vrm)
            files.append({"file": vrm.name, "lod": lod, "size_bytes": os.path.getsize(vrm)})
    manifest = out / f"{spec['id']}.manifest.json"
    record = {"id": spec["id"], "files": files}
    if prepared:
        record["prepared"] = prepared
        # What a .glb cannot carry: three.js runs no drivers, and only the .vrm holds constraints.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "avatars"))
        import correctives
        rig_file = out / f"{spec['id']}.rig.json"
        rules = {"id": spec["id"], "humanoid": spec.get("rig", {}).get("humanoid_map", {}), **correctives.player_rules()}
        rig_file.write_text(json.dumps(rules, indent=2), encoding="utf-8")
        files.append({"file": rig_file.name, "size_bytes": os.path.getsize(rig_file)})
    manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(manifest.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
