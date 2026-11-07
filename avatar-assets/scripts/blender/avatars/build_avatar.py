"""Build a stock avatar from its spec with MPFB 2 (prompts A2 onward).

In the open Blender, through tools/blender/send.py:
    import build_avatar; result = build_avatar.build_base(build_avatar.cv.require_spec("AV-01"))
Headless:
    blender --background --python scripts/blender/avatars/build_avatar.py -- --id AV-01

Needs the MPFB add-on and the CC0 packs in tools/blender/addons.lock.json.
"""
import importlib
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import conventions as cv  # noqa: E402

MPFB = "bl_ext.user_default.mpfb"

# MPFB macro values. A value missing here stops the build; nothing is guessed from free text.
GENDER = {"woman": 0.0, "man": 1.0}
AGE = {"20s": 0.5, "30s": 0.577, "40s": 0.654, "50s": 0.731}  # 0.5 = 25 years, 1.0 = 90 years
BUILD = {"average": {"muscle": 0.5, "weight": 0.5}}
REGION_RACE = {"East African": {"asian": 0.0, "caucasian": 0.0, "african": 1.0}}

# (asset type, file fragment, object name). Face assets every avatar shares.
FACE_ASSETS = (
    ("eyes", "high-poly/high-poly.mhclo", "Eyes"),
    ("teeth", "teeth_base/teeth_base.mhclo", "Teeth"),
    ("tongue", "tongue01/tongue01.mhclo", "Tongue"),
    ("eyebrows", "eyebrow001/eyebrow001.mhclo", "Eyebrows"),
    ("eyelashes", "eyelashes01/eyelashes01.mhclo", "Eyelashes"),
)


def services():
    return importlib.import_module(f"{MPFB}.services")


def macro_from_spec(spec):
    """Turn the spec's identity block into MPFB macro values."""
    identity = spec["identity"]
    macro = services().TargetService.get_default_macro_info_dict()
    try:
        macro.update(gender=GENDER[identity["gender"]], age=AGE[identity["age_range"]],
                     proportions=0.5, height=0.5, **BUILD[identity["build"]])
        macro["race"] = dict(REGION_RACE[identity["region"]])
    except KeyError as error:
        raise ValueError(f"{spec['id']}: no MPFB mapping for {error}; add one, do not guess") from error
    return macro


def visible_bounds(obj):
    """World-space (min, max) of the mesh as shown, so masked helper geometry is not counted."""
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    points = [obj.matrix_world @ vertex.co for vertex in mesh.vertices]
    evaluated.to_mesh_clear()
    return ([min(p[i] for p in points) for i in range(3)],
            [max(p[i] for p in points) for i in range(3)])


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def create_at_height(spec):
    """Create the body, measure it, and recreate it at exactly height_m."""
    human = services().HumanService
    macro = macro_from_spec(spec)
    body = human.create_human(macro_detail_dict=macro, scale=0.1, feet_on_ground=True)
    bpy.context.view_layer.update()
    low, high = visible_bounds(body)
    scale = 0.1 * spec["height_m"] / (high[2] - low[2])
    bpy.data.objects.remove(body)
    return human.create_human(macro_detail_dict=macro, scale=scale, feet_on_ground=True)


def add_face_assets(body):
    svc = services()
    for asset_type, fragment, name in FACE_ASSETS:
        path = svc.AssetService.find_asset_absolute_path(fragment, asset_subdir=asset_type)
        if path is None:
            raise FileNotFoundError(f"MPFB asset not found: {asset_type}/{fragment}")
        svc.HumanService.add_mhclo_asset(path, body, asset_type=asset_type, material_type="MAKESKIN").name = name


def build_base(spec):
    """A2: body, face assets and rig, saved as the master .blend."""
    clear_scene()
    body = create_at_height(spec)
    rig = services().HumanService.add_builtin_rig(body, spec["rig"]["mpfb_rig"], import_weights=True)
    add_face_assets(body)
    body.name = "Body"
    rig.name = f"{spec['id']}_rig"
    bpy.context.view_layer.update()

    low, high = visible_bounds(body)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    report = {
        "height_m": round(high[2] - low[2], 4),
        "feet_z": round(low[2], 4),
        "bones": len(rig.data.bones),
        "objects": {o.name: len(o.data.polygons) for o in meshes},
        "scales": {o.name: [round(v, 4) for v in o.scale] for o in [rig, body]},
    }
    folder = f"{spec['id']}_{spec['name']}"
    path = cv.repo_root() / "assets" / "avatars" / folder / f"{folder}.blend"
    report["blend"] = cv.save_blend_safely(str(path))
    return report


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    print(build_base(cv.require_spec(argv[argv.index("--id") + 1])))


if __name__ == "__main__":
    main()
