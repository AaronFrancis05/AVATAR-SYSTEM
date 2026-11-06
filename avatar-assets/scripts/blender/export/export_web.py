"""Export an avatar or scene to GLB (and VRM) per LOD, compress, validate (prompt S3).

    blender file.blend --background --python scripts/blender/export/export_web.py -- --id AV-01

Uses LOD<n> collections when they exist, otherwise exports everything as LOD0. Stops with a
clear message when a spec asks for VRM and the VRM add-on is missing.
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
    import bpy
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


def export_glb(path, coll):
    select_for(coll)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
        export_yup=True, export_morph=True, export_skins=True, export_animations=True,
    )


def optimise(path):
    """Run gltf-transform when available; returns a note for the manifest."""
    tool = find_tool("gltf-transform")
    if not tool:
        return "skipped: gltf-transform not found"
    textures = "ktx2" if shutil.which("ktx") else "false"  # KTX-Software is a separate install
    done = subprocess.run([tool, "optimize", str(path), str(path), "--compress", "meshopt", "--texture-compress", textures],
                          capture_output=True, text=True, shell=tool.endswith(".cmd"))
    label = "meshopt+ktx2" if textures == "ktx2" else "meshopt only: ktx not installed"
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
    tris, shape_keys = 0, set()
    for mesh in doc.get("meshes", []):
        shape_keys.update(mesh.get("extras", {}).get("targetNames", []))
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                tris += accessors[prim["indices"]]["count"] // 3
            else:
                tris += accessors[prim["attributes"]["POSITION"]]["count"] // 3
    return {
        "file": path.name, "size_bytes": os.path.getsize(path), "triangles": tris,
        "materials": len(doc.get("materials", [])), "shape_keys": sorted(shape_keys),
        "animations": [a.get("name", "") for a in doc.get("animations", [])],
    }


def export_vrm(path):
    if not hasattr(bpy.ops, "export_scene") or not hasattr(bpy.ops.export_scene, "vrm"):
        sys.exit("The spec asks for VRM but the VRM add-on is not enabled in this Blender.")
    bpy.ops.export_scene.vrm(filepath=str(path))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Export an asset for the web")
    parser.add_argument("--id", required=True)
    parser.add_argument("--specs", help="alternative specs folder")
    parser.add_argument("--out", help="alternative output folder")
    args = parser.parse_args(argv)
    if bpy is None:
        sys.exit("Run inside Blender: blender file.blend --background --python export_web.py -- --id ID")

    spec = cv.require_spec(args.id, args.specs)
    out = Path(args.out) if args.out else asset_folder(spec) / "export"
    lods = lod_collections() or {0: None}
    files = []
    for lod, coll in sorted(lods.items()):
        path = out / f"{asset_folder(spec).name}_LOD{lod}.glb"
        export_glb(path, coll)
        note = optimise(path)
        entry = describe(path)
        entry.update(lod=lod, optimise=note, validator=validate(path))
        files.append(entry)
    if spec["type"] == "avatar" and spec.get("rig", {}).get("vrm_humanoid"):
        vrm = out / f"{asset_folder(spec).name}.vrm"
        export_vrm(vrm)
        files.append({"file": vrm.name, "size_bytes": os.path.getsize(vrm)})
    manifest = out / f"{spec['id']}.manifest.json"
    manifest.write_text(json.dumps({"id": spec["id"], "files": files}, indent=2), encoding="utf-8")
    print(manifest.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
