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
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import hair as hair_styles  # noqa: E402

MPFB = "bl_ext.user_default.mpfb"

# MPFB macro values. A value missing here stops the build; nothing is guessed from free text.
GENDER = {"woman": 0.0, "man": 1.0}
AGE = {"20s": 0.5, "30s": 0.577, "40s": 0.654, "50s": 0.731}  # 0.5 = 25 years, 1.0 = 90 years
BUILD = {"average": {"muscle": 0.5, "weight": 0.5}}
REGION_RACE = {"East African": {"asian": 0.0, "caucasian": 0.0, "african": 1.0}}

# MPFB detail targets that soften what reads as male: jaw, chin, brow and neck. Lips stay as they
# are and the nose changes only slightly, so the face keeps the spec's East African features.
FACE_SHAPE = {
    "woman": {
        "head-oval": 0.5, "head-round": 0.2, "head-scale-horiz-decr": 0.2,
        "chin-width-decr": 0.6, "chin-bones-decr": 0.4,
        "neck-scale-horiz-decr": 0.5, "neck-scale-depth-decr": 0.3,
        "l-cheek-bones-incr": 0.3, "r-cheek-bones-incr": 0.3,
        "l-cheek-volume-incr": 0.25, "r-cheek-volume-incr": 0.25,
        "l-eye-scale-incr": 0.12, "r-eye-scale-incr": 0.12,
        "eyebrows-trans-up": 0.3, "forehead-trans-backward": 0.2,
        "nose-point-width-decr": 0.15,
        "mouth-upperlip-volume-decr": 0.3, "mouth-angles-up": 0.15,
    },
}

# Spec skin tone -> MPFB skin. Chosen by comparing renders under 5600 K light, not by age label.
SKIN = {"deep brown": "young_african_female"}
EYE = {"dark brown": "brown"}
SKIN_ROUGHNESS = 0.55
PORE_NORMAL_STRENGTH = 0.08
PORE_SEED = 1  # fixed, so a rebuild writes identical textures
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# (asset type, file fragment, object name). Face assets every avatar shares.
FACE_ASSETS = (
    ("eyes", "high-poly/high-poly.mhclo", "Eyes"),
    ("teeth", "teeth_base/teeth_base.mhclo", "Teeth"),
    ("tongue", "tongue01/tongue01.mhclo", "Tongue"),
    ("eyebrows", "eyebrow010/eyebrow010.mhclo", "Eyebrows"),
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


def shape_face(body, spec):
    """Apply the detail targets. Must run before the rig and face assets are fitted."""
    targets = services().TargetService
    for name, weight in FACE_SHAPE.get(spec["identity"]["gender"], {}).items():
        path = targets.target_full_path(name)
        if path is None:
            raise FileNotFoundError(f"MPFB target not found: {name}")
        targets.load_target(body, path, weight=weight, name=name)


def create_at_height(spec):
    """Create the shaped body, measure it, and recreate it at exactly height_m."""
    human = services().HumanService
    macro = macro_from_spec(spec)
    body = human.create_human(macro_detail_dict=macro, scale=0.1, feet_on_ground=True)
    shape_face(body, spec)
    bpy.context.view_layer.update()
    low, high = visible_bounds(body)
    scale = 0.1 * spec["height_m"] / (high[2] - low[2])
    bpy.data.objects.remove(body)
    body = human.create_human(macro_detail_dict=macro, scale=scale, feet_on_ground=True)
    shape_face(body, spec)
    return body


def add_face_assets(body):
    svc = services()
    for asset_type, fragment, name in FACE_ASSETS:
        path = svc.AssetService.find_asset_absolute_path(fragment, asset_subdir=asset_type)
        if path is None:
            raise FileNotFoundError(f"MPFB asset not found: {asset_type}/{fragment}")
        svc.HumanService.add_mhclo_asset(path, body, asset_type=asset_type, material_type="MAKESKIN").name = name


def paths(spec, hair_style=None):
    """(asset folder, .blend path). A hair override saves a review variant, not the master."""
    name = f"{spec['id']}_{spec['name']}"
    root = cv.repo_root() / "assets" / "avatars" / name
    suffix = f"--{hair_style.replace(' ', '-')}" if hair_style else ""
    return root, root / f"{name}{suffix}.blend"


def build_base(spec, hair_style=None):
    """A2 and A4: body, face assets, rig and scripted hair, saved as the master or a variant."""
    clear_scene()
    body = create_at_height(spec)
    rig = services().HumanService.add_builtin_rig(body, spec["rig"]["mpfb_rig"], import_weights=True)
    add_face_assets(body)
    root, blend = paths(spec, hair_style)
    hair_styles.build(hair_style or spec["look"]["hair_style"], body, rig, root / "textures")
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
    report["blend"] = cv.save_blend_safely(str(blend))
    return report


def load_pixels(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    pixels = np.array(image.pixels[:], dtype=np.float32).reshape(height, width, 4)
    bpy.data.images.remove(image)
    return pixels


def save_png(pixels, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    height, width = pixels.shape[:2]
    image = bpy.data.images.new(path.stem, width, height, alpha=True)
    image.pixels.foreach_set(np.clip(pixels, 0, 1).ravel())
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)
    return path


def blur(field, passes):
    for _ in range(passes):
        field = (field + np.roll(field, 1, 0) + np.roll(field, -1, 0)) / 3
        field = (field + np.roll(field, 1, 1) + np.roll(field, -1, 1)) / 3
    return field


def grade_skin(pixels):
    """Pull the orange out of the midtones so the skin reads as deep brown."""
    out = pixels.copy()
    rgb = out[..., :3]
    grey = (rgb @ LUMA)[..., None]
    out[..., :3] = (rgb * 0.85 + grey * 0.15) * np.array([0.93, 0.95, 0.97], dtype=np.float32)
    return out


def grade_iris(pixels):
    """Darken and neutralise the iris only; the sclera is bright, so a luminance mask skips it."""
    out = pixels.copy()
    rgb = out[..., :3]
    grey = (rgb @ LUMA)[..., None]
    mask = np.clip((0.55 - grey) / 0.2, 0, 1)
    target = (rgb * 0.55 + grey * 0.45) * np.array([0.5, 0.42, 0.36], dtype=np.float32)
    out[..., :3] = rgb * 0.85 * (1 - mask) + target * mask  # 0.85 calms the sclera
    return out


def pore_textures(size):
    """Return (normal, ORM) maps. Pores are seeded noise, so they rebuild identically."""
    noise = np.random.default_rng(PORE_SEED).standard_normal((size, size)).astype(np.float32)
    height = noise - blur(noise, 2)
    height /= np.abs(height).max()
    grad_y, grad_x = np.gradient(height)
    normal = np.dstack((-grad_x * 1.5, -grad_y * 1.5, np.ones_like(height)))
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    alpha = np.ones_like(height)
    normal_map = np.dstack((normal * 0.5 + 0.5, alpha))
    orm = np.dstack((alpha, SKIN_ROUGHNESS + height * 0.05, np.zeros_like(height), alpha))
    return normal_map, orm


def image_node(tree, path, non_color=False):
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        node.image.colorspace_settings.name = "Non-Color"
    return node


def principled(material):
    """Reset a material to one Principled BSDF and return (tree, bsdf)."""
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    return tree, bsdf


def texture_path(obj):
    image = next(n.image for n in obj.material_slots[0].material.node_tree.nodes
                 if n.bl_idname == "ShaderNodeTexImage" and n.image)
    return bpy.path.abspath(image.filepath)


def apply_skin(spec, body, folder):
    svc = services()
    name = SKIN[spec["look"]["skin_tone"]]
    path = svc.AssetService.find_asset_absolute_path(f"{name}/{name}.mhmat", asset_subdir="skins")
    if path is None:
        raise FileNotFoundError(f"MPFB skin not found: {name}")
    svc.HumanService.set_character_skin(path, body, skin_type="GAMEENGINE", material_instances=False)
    base = save_png(grade_skin(load_pixels(texture_path(body))), folder / "skin_base_color.png")
    normal, orm = pore_textures(cv.TEX_SIZE[0])
    normal = save_png(normal, folder / "skin_normal.png")
    orm = save_png(orm, folder / "skin_orm.png")

    material = body.material_slots[0].material
    material.name = "Skin"
    tree, bsdf = principled(material)
    tree.links.new(image_node(tree, base).outputs["Color"], bsdf.inputs["Base Color"])
    split = tree.nodes.new("ShaderNodeSeparateColor")
    tree.links.new(image_node(tree, orm, non_color=True).outputs["Color"], split.inputs["Color"])
    tree.links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
    tree.links.new(split.outputs["Blue"], bsdf.inputs["Metallic"])
    bump = tree.nodes.new("ShaderNodeNormalMap")
    bump.inputs["Strength"].default_value = PORE_NORMAL_STRENGTH
    tree.links.new(image_node(tree, normal, non_color=True).outputs["Color"], bump.inputs["Color"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Subsurface Weight"].default_value = 0.25  # Cycles only; the web keeps the baked look
    bsdf.inputs["Subsurface Scale"].default_value = 0.01


def apply_eyes(spec, eyes, folder):
    if spec["look"]["eye_colour"] not in EYE:
        raise ValueError(f"{spec['id']}: no eye mapping for {spec['look']['eye_colour']!r}")
    base = save_png(grade_iris(load_pixels(texture_path(eyes))), folder / "eye_base_color.png")
    material = eyes.material_slots[0].material
    material.name = "Eyes"
    tree, bsdf = principled(material)
    image = image_node(tree, base)
    tree.links.new(image.outputs["Color"], bsdf.inputs["Base Color"])
    tree.links.new(image.outputs["Alpha"], bsdf.inputs["Alpha"])  # the cornea shell maps to alpha 0
    material.surface_render_method = "BLENDED"
    bsdf.inputs["Roughness"].default_value = 0.08  # wet highlight
    bsdf.inputs["Coat Weight"].default_value = 1.0  # clear cornea
    bsdf.inputs["Coat Roughness"].default_value = 0.03


def apply_teeth(teeth):
    material = teeth.material_slots[0].material
    material.name = "Teeth"
    bsdf = next(n for n in material.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.35


def apply_materials(spec, hair_style=None):
    """A3: web-safe Principled materials and their textures. Hair brings its own (hair.py)."""
    root, blend = paths(spec, hair_style)
    folder = root / "textures"
    objects = bpy.data.objects
    apply_skin(spec, objects["Body"], folder)
    apply_eyes(spec, objects["Eyes"], folder)
    apply_teeth(objects["Teeth"])
    return {"blend": cv.save_blend_safely(str(blend)),
            "textures": sorted(p.name for p in folder.iterdir())}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    spec = cv.require_spec(argv[argv.index("--id") + 1])
    hair_style = argv[argv.index("--hair") + 1] if "--hair" in argv else None
    print(build_base(spec, hair_style))
    print(apply_materials(spec, hair_style))


if __name__ == "__main__":
    main()
