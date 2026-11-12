"""Build a stock avatar from its spec with MPFB 2 (prompts A2 onward).

In the open Blender, through tools/blender/send.py:
    import build_avatar; result = build_avatar.build_base(build_avatar.cv.require_spec("AV-01"))
Headless:
    blender --background --python scripts/blender/avatars/build_avatar.py -- --id AV-01
    blender AV-01_Amara.blend --background --python .../build_avatar.py -- --id AV-01 --only face
    ... --only visemes     # A7, from the recipe in specs/visemes.yaml

Needs the MPFB add-on and the CC0 packs in tools/blender/addons.lock.json.
"""
import importlib
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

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

# Spec outfit -> CC0 MPFB garments and flat colours (sRGB). Chosen from a render of every plain
# CC0 option; the packs' own textures carry distress marks and logos, so colours replace them.
OUTFIT = {
    "smart casual, plain blouse and trousers": {
        "Top": ("toigo_basic_tucked_t-shirt", (0.13, 0.35, 0.38)),
        "Bottom": ("toigo_wool_pants", (0.12, 0.12, 0.13)),
    },
}
PIN_DEPTH_M = 0.03  # collar and waistband rows that cloth simulation keeps fixed

# Small face parts share one 2048 atlas and one material, so the avatar stays within 6 materials.
FACE_ATLAS = {"Teeth": (0.0, 0.5), "Tongue": (0.5, 0.5), "Eyebrows": (0.0, 0.0), "Eyelashes": (0.5, 0.0)}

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


def pin_rows(obj, keep):
    """Vertex group 'pin': the verts `keep` selects, in world space, for cloth simulation."""
    group = obj.vertex_groups.new(name="pin")
    chosen = [v.index for v in obj.data.vertices if keep(obj.matrix_world @ v.co)]
    group.add(chosen, 1.0, "REPLACE")
    return len(chosen)


def hide_under_garments(body, garments):
    """Mask body vertices a garment covers, eroded one ring so hems and collars stay clean."""
    from collections import defaultdict

    from mathutils.bvhtree import BVHTree

    graph = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(g, graph) for g in garments]
    mesh = body.data
    body_group = body.vertex_groups["body"].index
    rotation = body.matrix_world.to_3x3()
    covered = set()
    for vertex in mesh.vertices:
        if not any(g.group == body_group and g.weight > 0.5 for g in vertex.groups):
            continue  # helper geometry is already masked
        origin = body.matrix_world @ vertex.co
        normal = (rotation @ vertex.normal).normalized()
        if any(t.ray_cast(origin + normal * 0.001, normal, 0.05)[0] is not None for t in trees):
            covered.add(vertex.index)
    neighbours = defaultdict(set)
    for edge in mesh.edges:
        a, b = edge.vertices
        neighbours[a].add(b)
        neighbours[b].add(a)
    hidden = set(covered)
    for _ in range(2):  # two rings, so nothing hidden shows inside a sleeve or collar
        hidden = {i for i in hidden if neighbours[i] <= hidden}
    hidden = sorted(hidden)
    body.vertex_groups.new(name="Delete.outfit").add(hidden, 1.0, "REPLACE")
    mask = body.modifiers.new("Hide under outfit", "MASK")
    mask.vertex_group = "Delete.outfit"
    mask.invert_vertex_group = True
    return len(hidden)


def add_outfit(spec, body, rig):
    """A5: fitted Top and Bottom from MPFB, rigged by MPFB's weight transfer, with pin groups."""
    svc = services()
    outfit = spec["look"]["outfit"]
    if outfit not in OUTFIT:
        raise ValueError(f"{spec['id']}: no garment mapping for {outfit!r}")
    neck_z = (rig.matrix_world @ rig.data.bones["neck_01"].head_local).z
    garments = []
    for name, (asset, _) in OUTFIT[outfit].items():
        path = svc.AssetService.find_asset_absolute_path(f"{asset}/{asset}.mhclo", asset_subdir="clothes")
        if path is None:
            raise FileNotFoundError(f"MPFB garment not found: {asset}")
        obj = svc.HumanService.add_mhclo_asset(path, body, asset_type="Clothes", material_type="MAKESKIN")
        obj.name = name
        garments.append(obj)
        bpy.context.view_layer.update()
        if name == "Top":
            pin_rows(obj, lambda p: p.z > neck_z - PIN_DEPTH_M and (p.x ** 2 + (p.y + 0.03) ** 2) < 0.11 ** 2)
        else:
            top_z = max((obj.matrix_world @ v.co).z for v in obj.data.vertices)
            pin_rows(obj, lambda p: p.z > top_z - PIN_DEPTH_M)
    return hide_under_garments(body, garments)


def build_base(spec, hair_style=None):
    """A2 and A4: body, face assets, rig and scripted hair, saved as the master or a variant."""
    clear_scene()
    body = create_at_height(spec)
    rig = services().HumanService.add_builtin_rig(body, spec["rig"]["mpfb_rig"], import_weights=True)
    add_face_assets(body)
    root, blend = paths(spec, hair_style)
    hair_styles.build(hair_style or spec["look"]["hair_style"], body, rig, root / "textures")
    hidden = add_outfit(spec, body, rig)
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
        "body_modifiers": [(m.type, getattr(m, "vertex_group", "")) for m in body.modifiers],
        "hidden_under_outfit": hidden,
        "pins": {o.name: len([v for v in o.data.vertices if any(g.group == o.vertex_groups["pin"].index for g in v.groups)])
                 for o in meshes if "pin" in o.vertex_groups},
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
    image.pixels.foreach_set(np.clip(pixels, 0, 1).astype(np.float32).ravel())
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


def quadrant(pixels, size):
    """Resample an RGBA image to size x size by block mean or nearest repeat."""
    height = pixels.shape[0]
    if height > size:
        f = height // size
        return pixels.reshape(size, f, size, f, 4).mean(axis=(1, 3))
    if height < size:
        return np.repeat(np.repeat(pixels, size // height, axis=0), size // height, axis=1)
    return pixels


def apply_face_atlas(objects, folder):
    """Teeth, Tongue, Eyebrows and Eyelashes: one 2048 atlas, one alpha-clipped material."""
    size = cv.TEX_SIZE[0]
    half = size // 2
    atlas = np.zeros((size, size, 4), dtype=np.float32)
    for name, (ox, oy) in FACE_ATLAS.items():
        obj = objects[name]
        pixels = quadrant(load_pixels(texture_path(obj)), half)
        x, y = int(ox * size), int(oy * size)
        atlas[y:y + half, x:x + half] = pixels
        uv = obj.data.uv_layers.active.data
        for loop in uv:
            loop.uv = (loop.uv.x * 0.5 + ox, loop.uv.y * 0.5 + oy)
    path = save_png(atlas, folder / "face_parts_base_color.png")
    material = objects["Teeth"].material_slots[0].material
    material.name = "Teeth"
    tree, bsdf = principled(material)
    image = image_node(tree, path)
    tree.links.new(image.outputs["Color"], bsdf.inputs["Base Color"])
    clip = tree.nodes.new("ShaderNodeMath")
    clip.operation = "GREATER_THAN"
    clip.inputs[1].default_value = 0.5
    tree.links.new(image.outputs["Alpha"], clip.inputs[0])
    tree.links.new(clip.outputs[0], bsdf.inputs["Alpha"])
    material.surface_render_method = "DITHERED"
    bsdf.inputs["Roughness"].default_value = 0.4
    for name in FACE_ATLAS:
        obj = objects[name]
        for slot in obj.material_slots:
            slot.material = material


def fabric_normal(folder):
    """A fine weave normal map shared by both garments; seeded, so it rebuilds identically."""
    size = 512
    y, x = np.mgrid[0:size, 0:size]
    noise = np.random.default_rng(PORE_SEED + 1).standard_normal((size, size)).astype(np.float32)
    weave = 0.5 * (np.sin(x * 2 * np.pi / 4) + np.sin(y * 2 * np.pi / 4)) + 0.6 * (noise - blur(noise, 1))
    grad_y, grad_x = np.gradient(weave / np.abs(weave).max())
    normal = np.dstack((-grad_x * 2.0, -grad_y * 2.0, np.ones_like(weave)))
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return save_png(np.dstack((normal * 0.5 + 0.5, np.ones_like(weave))), folder / "fabric_normal.png")


def apply_garments(spec, objects, folder):
    normal = fabric_normal(folder)
    for name, (_, colour) in OUTFIT[spec["look"]["outfit"]].items():
        obj = objects[name]
        material = obj.material_slots[0].material
        material.name = name
        tree, bsdf = principled(material)
        bsdf.inputs["Base Color"].default_value = (*[c ** 2.2 for c in colour], 1.0)  # sRGB to linear
        bsdf.inputs["Roughness"].default_value = 0.85
        bsdf.inputs["Specular IOR Level"].default_value = 0.3
        bump = tree.nodes.new("ShaderNodeNormalMap")
        bump.inputs["Strength"].default_value = 0.4
        tree.links.new(image_node(tree, normal, non_color=True).outputs["Color"], bump.inputs["Color"])
        tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        for slot in obj.material_slots:
            slot.material = material


def apply_materials(spec, hair_style=None):
    """A3: web-safe Principled materials and their textures. Hair brings its own (hair.py)."""
    root, blend = paths(spec, hair_style)
    folder = root / "textures"
    objects = bpy.data.objects
    apply_skin(spec, objects["Body"], folder)
    apply_eyes(spec, objects["Eyes"], folder)
    apply_face_atlas(objects, folder)
    apply_garments(spec, objects, folder)
    used = {s.material for o in bpy.data.objects if o.type == "MESH" for s in o.material_slots}
    for material in [m for m in bpy.data.materials if m not in used]:
        bpy.data.materials.remove(material, do_unlink=True)
    return {"blend": cv.save_blend_safely(str(blend)),
            "materials": sorted(m.name for m in bpy.data.materials),
            "textures": sorted(p.name for p in folder.iterdir())}


FACE_PARTS = ("Teeth", "Tongue", "Eyes", "Eyebrows", "Eyelashes")


def mirror_pairs(body):
    """Rebuild every *Right key as the exact mirror of its *Left key (prompt A6 constraint).

    The pack's own pairs differ by up to 1.1 mm (mouthSmile, measured 2026-11-11). The base
    mesh is symmetric, so each vertex's mirror is its nearest neighbour across x = 0.
    """
    from mathutils.kdtree import KDTree

    keys = body.data.shape_keys.key_blocks
    basis = [v.co.copy() for v in keys[0].data]
    tree = KDTree(len(basis))
    for index, co in enumerate(basis):
        tree.insert(co, index)
    tree.balance()
    mirror = [tree.find((-co.x, co.y, co.z))[1] for co in basis]
    for left in [n for n in cv.ARKIT_52 if n.endswith("Left")]:
        source, target = keys[left].data, keys[left[:-4] + "Right"].data
        for index, partner in enumerate(mirror):
            delta = source[partner].co - basis[partner]
            target[index].co = basis[index] + Vector((-delta.x, delta.y, delta.z))


def add_face_shapes(spec, hair_style=None):
    """A6: all 52 ARKit face shapes from MPFB's CC0 faceunits01 pack, carried to the face parts.

    Every avatar gets the full 52 so later ones can transfer from this master; QA checks only
    the names the spec's face.arkit_set declares. Teeth, Tongue, Eyes, Eyebrows and Eyelashes
    get a matching key wherever a shape moves the helper geometry they are fitted to (MPFB's
    MHCLO interpolation), so jaw shapes move the teeth and blinks move the lashes. Right keys
    are exact mirrors of Left keys. Garments and hair keep no face keys. Rerunning replaces,
    never stacks.
    """
    face = services().FaceService
    if not face.is_faceunits01_installed(force_recheck=True):
        raise FileNotFoundError("faceunits01 pack not installed; see tools/blender/addons.lock.json")
    body = bpy.data.objects["Body"]
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data.shape_keys:
            for key in [k for k in obj.data.shape_keys.key_blocks if k.name in cv.ARKIT_52]:
                obj.shape_key_remove(key)
    face.load_targets(body, load_microsoft_visemes=False, load_meta_visemes=False, load_arkit_faceunits=True)
    keys = body.data.shape_keys.key_blocks
    missing = [n for n in cv.ARKIT_52 if n not in keys]
    if missing:
        raise ValueError(f"faceunits01 did not provide {missing}")
    for name in cv.ARKIT_52:
        keys[name].value = 0.0
    mirror_pairs(body)
    face.interpolate_targets(body)
    for obj in bpy.data.objects:
        if obj is not body and obj.type == "MESH" and obj.data.shape_keys and obj.name.split(".")[0] not in FACE_PARTS:
            for key in [k for k in obj.data.shape_keys.key_blocks if k.name in cv.ARKIT_52]:
                obj.shape_key_remove(key)
    _, blend = paths(spec, hair_style)
    carried = {o.name: len([k for k in o.data.shape_keys.key_blocks if k.name in cv.ARKIT_52])
               for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys}
    return {"blend": cv.save_blend_safely(str(blend)), "qa_checks": spec["face"]["arkit_set"],
            "keys_per_object": carried}


VISEME_FRAMES = 4  # MO-VIS-TEST holds each viseme this many frames (prompt A7)


def viseme_recipe():
    """specs/visemes.yaml: one entry per runtime viseme name, shared by every avatar."""
    recipe = cv.read_yaml(cv.repo_root() / "specs" / "visemes.yaml")
    entries = recipe.get("visemes", {})
    missing = [n for n in cv.VISEMES_15 if n not in entries]
    if missing:
        raise ValueError(f"specs/visemes.yaml lacks {missing}")
    return recipe, entries


def viseme_test_action(objects):
    """MO-VIS-TEST: cycle the 15 visemes, VISEME_FRAMES each, on every mesh that has them."""
    scene = bpy.context.scene
    scene.render.fps = cv.FPS
    scene.frame_start = 1
    scene.frame_end = len(cv.VISEMES_15) * VISEME_FRAMES
    for obj in objects:
        key = obj.data.shape_keys
        if key.animation_data and key.animation_data.action:
            bpy.data.actions.remove(key.animation_data.action)
        for index, name in enumerate(cv.VISEMES_15):
            if name not in key.key_blocks:
                continue
            block = key.key_blocks[name]
            frame = index * VISEME_FRAMES + 1
            for at, value in ((frame - VISEME_FRAMES, 0.0), (frame, 1.0), (frame + VISEME_FRAMES, 0.0)):
                if 1 <= at <= scene.frame_end:
                    block.value = value
                    block.keyframe_insert("value", frame=at)
            block.value = 0.0
        action = key.animation_data.action
        action.name = "MO-VIS-TEST" if obj.name == "Body" else f"MO-VIS-TEST-{obj.name}"
        action.use_fake_user = True
    scene.frame_set(1)


def add_visemes(spec, hair_style=None):
    """A7: the 15 runtime visemes from specs/visemes.yaml, carried to the face parts.

    Each recipe entry is either a visemes02 target name (CC0, authored by MakeHuman, the agreed
    route in docs/build-plan.md) or a `mix` of ARKit keys and weights, made with "new shape
    from mix". Keys are renamed to the runtime names in conventions.VISEMES_15, so the player
    never sees pack names. Rerunning replaces, never stacks.
    """
    face = services().FaceService
    recipe, entries = viseme_recipe()
    body = bpy.data.objects["Body"]
    viseme_names = set(cv.VISEMES_15) | set(cv.MPFB_VISEME_MAP)
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data.shape_keys:
            for key in [k for k in obj.data.shape_keys.key_blocks if k.name in viseme_names]:
                obj.shape_key_remove(key)
    pack_names = {name: entry for name, entry in entries.items() if isinstance(entry, str)}
    if pack_names:
        face.load_targets(body, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=False)
    keys = body.data.shape_keys.key_blocks
    for name, entry in entries.items():
        if isinstance(entry, str):
            if entry not in keys:
                raise ValueError(f"visemes02 did not provide {entry} for {name}")
            keys[entry].value = 0.0
        else:
            for arkit, weight in entry["mix"].items():
                keys[arkit].value = float(weight)
            body.shape_key_add(name=f"viseme_{name}", from_mix=True)
            for arkit in entry["mix"]:
                keys[arkit].value = 0.0
            keys[f"viseme_{name}"].value = 0.0
    for name in [k.name for k in keys if k.name.startswith("viseme_") and k.name not in pack_names.values()
                 and k.name[7:] not in entries]:
        body.shape_key_remove(keys[name])  # pack visemes the recipe does not use
    face.interpolate_targets(body)
    rename = {entry: name for name, entry in pack_names.items()}
    rename.update({f"viseme_{name}": name for name, entry in entries.items() if not isinstance(entry, str)})
    carried = {}
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data.shape_keys:
            continue
        for key in obj.data.shape_keys.key_blocks:
            if key.name in rename:
                key.name = rename[key.name]
        if obj is not body and obj.name.split(".")[0] not in FACE_PARTS:
            for key in [k for k in obj.data.shape_keys.key_blocks if k.name in cv.VISEMES_15]:
                obj.shape_key_remove(key)
        count = len([k for k in obj.data.shape_keys.key_blocks if k.name in cv.VISEMES_15])
        if count:
            carried[obj.name] = count
    viseme_test_action([bpy.data.objects[n] for n in carried])
    _, blend = paths(spec, hair_style)
    return {"blend": cv.save_blend_safely(str(blend)), "source": recipe.get("source"),
            "keys_per_object": carried, "actions": sorted(a.name for a in bpy.data.actions)}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    spec = cv.require_spec(argv[argv.index("--id") + 1])
    hair_style = argv[argv.index("--hair") + 1] if "--hair" in argv else None
    if "--only" in argv:  # one step on the open file, e.g. "face" for A6
        steps = {"face": add_face_shapes, "visemes": add_visemes}
        print(steps[argv[argv.index("--only") + 1]](spec, hair_style))
        return
    print(build_base(spec, hair_style))
    print(apply_materials(spec, hair_style))
    print(add_face_shapes(spec, hair_style))
    print(add_visemes(spec, hair_style))


if __name__ == "__main__":
    main()
