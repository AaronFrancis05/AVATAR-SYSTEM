"""Build a stock avatar from its spec with MPFB 2 (prompts A2 onward).

In the open Blender, through tools/blender/send.py:
    import build_avatar; result = build_avatar.build_base(build_avatar.cv.require_spec("AV-01"))
Headless:
    blender --background --python scripts/blender/avatars/build_avatar.py -- --id AV-01
    blender AV-01_Amara.blend --background --python .../build_avatar.py -- --id AV-01 --only face
    ... --only visemes     # A7, from the recipe in specs/visemes.yaml
    ... --only hair        # rebuild the scripted hair (hair.py) on the file
    ... --only mask        # redo the body mask under the outfit (from the garments' .mhclo binding)
    ... --only rig         # A8, VRM humanoid map, 4 bone influences per vertex, correctives, MO-RIG-TEST action
    ... --only correctives # A8, rebuild the pose correctives (specs/correctives.yaml) on the rigged file
    ... --only fit         # A8, refit the skin under the outfit to the 12 test poses on the rigged file
    ... --save-as <path>   # save the result there, not over the avatar's own .blend (a trial build)

Needs the MPFB add-on and the CC0 packs in tools/blender/addons.lock.json.
"""
import importlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import correctives  # noqa: E402
import hair as hair_styles  # noqa: E402
import rig_poses  # noqa: E402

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
HIDE_RAY_M = 0.3    # a bound body vertex is masked if cloth lies within this along its normal
HIDE_NEAR_M = 0.02  # ...or if it is this far outside the cloth surface (skin already through it)
POKE_DEPTH_M = 0.02  # visible skin under the outfit this close outside the cloth: poke-through
SOURCE_WEIGHTS_PROP = "rig_source_weights"  # the body's MPFB weights, kept for joint smoothing
FOOTPRINT_ISLAND_MAX = 300  # skin islands this small inside a garment's footprint count as under it
OPENING_MARGIN_RINGS = 4  # rings of skin left visible next to an opening; 2 showed a gap at the collar
HEM_RINGS = 3  # rings of skin next to a garment opening that show at the hem by design
# Fit under the outfit (fit_under_outfit): the mask and skin are adjusted to the MO-RIG-TEST poses.
REST_MASK = "Delete.outfit.rest"  # the mask as the mask step made it; the fit starts from it every run
FIT_KEY = "fit_under_outfit"      # always-on shape key that holds the skin's inward move
FIT_CLEAR_M = 0.0015              # visible skin under the outfit stays this far under the cloth
FIT_MAX_M = 0.008                 # the build fails if skin would have to move further than this
FIT_ROUNDS = 5
FIT_FADE_RINGS = 2                # rings by an opening where the move fades out, so bare skin keeps its shape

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


SAVE_AS = None  # --save-as <path>: where the steps save, so a trial build leaves the master alone


def paths(spec, hair_style=None):
    """(asset folder, .blend path). A hair override saves a review variant, not the master."""
    name = f"{spec['id']}_{spec['name']}"
    root = cv.repo_root() / "assets" / "avatars" / name
    suffix = f"--{hair_style.replace(' ', '-')}" if hair_style else ""
    return root, Path(SAVE_AS) if SAVE_AS else root / f"{name}{suffix}.blend"


def pin_rows(obj, keep):
    """Vertex group 'pin': the verts `keep` selects, in world space, for cloth simulation."""
    group = obj.vertex_groups.new(name="pin")
    chosen = [v.index for v in obj.data.vertices if keep(obj.matrix_world @ v.co)]
    group.add(chosen, 1.0, "REPLACE")
    return len(chosen)


def shaped_vertices(obj):
    """World positions and normals of `obj` as shaped and posed, with masks and subdivision off.

    MPFB keeps the body's macros and face targets as shape keys, so `vertex.co` is the unshaped
    base mesh; anything measured against the garments must use these positions instead.
    """
    switched = [(m, m.show_viewport) for m in obj.modifiers if m.type != "ARMATURE"]
    for m, _ in switched:
        m.show_viewport = False
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    rotation = obj.matrix_world.to_3x3()
    points = [(obj.matrix_world @ v.co, (rotation @ v.normal).normalized()) for v in mesh.vertices]
    evaluated.to_mesh_clear()
    for m, shown in switched:
        m.show_viewport = shown
    bpy.context.view_layer.update()
    return points


class render_subdivision:
    """Context: garments at their render subdivision, so measurements match the rendered cloth."""

    def __init__(self, garments):
        self.mods = [m for g in garments for m in g.modifiers if m.type == "SUBSURF"]

    def __enter__(self):
        self.saved = [(m, m.levels, m.show_viewport) for m in self.mods]
        for m in self.mods:
            m.levels, m.show_viewport = m.render_levels, m.show_render
        bpy.context.view_layer.update()
        return self

    def __exit__(self, *exc):
        for m, levels, shown in self.saved:
            m.levels, m.show_viewport = levels, shown
        bpy.context.view_layer.update()


def garment_footprint(body, garments):
    """Body skin under the outfit by design: the vertices each garment is bound to in its .mhclo
    (every garment vertex follows 3 body vertices), grown to the faces they touch."""
    mhclo_class = importlib.import_module(f"{MPFB}.entities.clothes.mhclo").Mhclo
    mesh = body.data
    body_group = body.vertex_groups["body"].index
    skin = {v.index for v in mesh.vertices if any(g.group == body_group and g.weight > 0.5 for g in v.groups)}
    bound = set()
    for garment, mhclo_path in garments.items():
        mhclo = mhclo_class()
        mhclo.load(str(mhclo_path))
        if len(mhclo.verts) != len(garment.data.vertices):
            raise ValueError(f"{garment.name}: {mhclo_path} binds {len(mhclo.verts)} vertices, mesh has "
                             f"{len(garment.data.vertices)}")
        for binding in mhclo.verts.values():
            bound.update(v for v, w in zip(binding["verts"], binding["weights"]) if w > 0)
    footprint = {i for p in mesh.polygons if any(v in bound for v in p.vertices) for i in p.vertices} & skin
    # The binding is sparse where the body is dense (a nipple, for one), leaving small islands of
    # skin inside the footprint. Fill islands; the openings (neck, arms, legs) are far larger.
    neighbours = vertex_neighbours(mesh)
    outside, filled = skin - footprint, set()
    unvisited = set(outside)
    while unvisited:  # whole connected components, so an opening is never split into small pieces
        start = unvisited.pop()
        island, stack = {start}, [start]
        while stack:
            for j in neighbours[stack.pop()] & unvisited:
                unvisited.discard(j)
                island.add(j)
                stack.append(j)
        if len(island) <= FOOTPRINT_ISLAND_MAX:
            filled |= island
    return footprint | filled


def vertex_neighbours(mesh):
    from collections import defaultdict

    neighbours = defaultdict(set)
    for edge in mesh.edges:
        a, b = edge.vertices
        neighbours[a].add(b)
        neighbours[b].add(a)
    return neighbours


def near_cloth(trees, point, normal):
    """True if the skin is hidden by cloth: cloth lies over the point along its normal, or the
    skin has come through the cloth (just outside its surface, so no cloth is in front of it).
    Skin just under a hem or collar edge with no cloth over it is not hidden: it shows through
    the opening, so masking it would leave a hole."""
    if any(t.ray_cast(point + normal * 0.001, normal, HIDE_RAY_M)[0] is not None for t in trees):
        return True
    for tree in trees:
        location, cloth_normal, _, _ = tree.find_nearest(point, HIDE_NEAR_M)
        if location is not None and (point - location).dot(cloth_normal) > 0:
            return True
    return False


def hide_under_garments(body, garments, margin_rings=OPENING_MARGIN_RINGS):
    """Mask the body skin a garment covers, so it cannot show through the cloth (A8 fix).

    `garments` maps each garment object to its .mhclo. The garment footprint, kept where cloth
    is over the skin or the skin has come through it (cloth at render subdivision), less the
    rings next to each opening (OPENING_MARGIN_RINGS). Rerunning replaces the group and reuses the modifier.
    """
    from mathutils.bvhtree import BVHTree

    mesh = body.data
    for garment in garments:  # BVHTree.FromObject works in object space; positions here are world
        if garment.matrix_world != Matrix.Identity(4):
            raise ValueError(f"{garment.name} is not at the world origin; the cloth test assumes it is")
    footprint = garment_footprint(body, garments)
    shaped = shaped_vertices(body)
    with render_subdivision(garments):
        graph = bpy.context.evaluated_depsgraph_get()
        trees = [BVHTree.FromObject(g, graph) for g in garments]
        covered = {i for i in footprint if near_cloth(trees, *shaped[i])}
    neighbours = vertex_neighbours(mesh)
    # Keep a few rings of skin visible next to every garment opening (neck, arms, legs, and the
    # uncovered skin joined to them), so no hole shows at a hem, cuff or collar. Uncovered
    # pockets inside the footprint are under the cloth and get no margin: a margin around them
    # would uncover skin that already passes through the cloth.
    body_group = body.vertex_groups["body"].index
    skin = {v.index for v in mesh.vertices if any(g.group == body_group and g.weight > 0.5 for g in v.groups)}
    shown, stack = skin - footprint, list(skin - footprint)
    while stack:  # grow the openings through uncovered skin only
        for j in neighbours[stack.pop()]:
            if j in skin and j not in covered and j not in shown:
                shown.add(j)
                stack.append(j)
    margin = set(shown)
    for _ in range(margin_rings):
        margin |= {j for i in margin for j in neighbours[i]}
    hidden = sorted(covered - margin)
    if "Delete.outfit" in body.vertex_groups:
        body.vertex_groups.remove(body.vertex_groups["Delete.outfit"])
    body.vertex_groups.new(name="Delete.outfit").add(hidden, 1.0, "REPLACE")
    if REST_MASK in body.vertex_groups:
        body.vertex_groups.remove(body.vertex_groups[REST_MASK])
    body.vertex_groups.new(name=REST_MASK).add(hidden, 1.0, "REPLACE")
    mask = body.modifiers.get("Hide under outfit") or body.modifiers.new("Hide under outfit", "MASK")
    mask.vertex_group = "Delete.outfit"
    mask.invert_vertex_group = True
    return len(hidden)


def outfit_garments(spec):
    """{garment object: its .mhclo path} for the spec's outfit, from the objects in the file."""
    outfit = spec["look"]["outfit"]
    if outfit not in OUTFIT:
        raise ValueError(f"{spec['id']}: no garment mapping for {outfit!r}")
    garments = {}
    for name, (asset, _) in OUTFIT[outfit].items():
        path = services().AssetService.find_asset_absolute_path(f"{asset}/{asset}.mhclo", asset_subdir="clothes")
        if path is None:
            raise FileNotFoundError(f"MPFB garment not found: {asset}")
        garments[bpy.data.objects[name]] = path
    return garments


def rebuild_hair(spec, hair_style=None):
    """Rerun A4's scripted hair on an existing file: the old Hair object, mesh, material and
    images go first, so the new ones keep their names and no stale texture is reused."""
    root, blend = paths(spec, hair_style)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    old = bpy.data.objects.get("Hair")
    if old is not None:
        materials = [slot.material for slot in old.material_slots if slot.material]
        mesh = old.data
        bpy.data.objects.remove(old)
        bpy.data.meshes.remove(mesh)
        for material in [m for m in materials if m.users == 0]:
            images = [n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
            bpy.data.materials.remove(material)
            for image in [i for i in images if i.users == 0]:
                bpy.data.images.remove(image)
    rig_poses.reset(rig)
    hair = hair_styles.build(hair_style or spec["look"]["hair_style"], bpy.data.objects["Body"], rig,
                             root / "textures")
    return {"blend": cv.save_blend_safely(str(blend)), "hair": hair.name, "vertices": len(hair.data.vertices),
            "materials": sorted(m.name for m in bpy.data.materials)}


def remask_outfit(spec, hair_style=None):
    """Rerun the outfit mask on an existing file (A8 fix: skin poked through the t-shirt)."""
    hidden = hide_under_garments(bpy.data.objects["Body"], outfit_garments(spec))
    _, blend = paths(spec, hair_style)
    return {"blend": cv.save_blend_safely(str(blend)), "hidden_under_outfit": hidden}


def add_outfit(spec, body, rig):
    """A5: fitted Top and Bottom from MPFB, rigged by MPFB's weight transfer, with pin groups."""
    svc = services()
    outfit = spec["look"]["outfit"]
    if outfit not in OUTFIT:
        raise ValueError(f"{spec['id']}: no garment mapping for {outfit!r}")
    neck_z = (rig.matrix_world @ rig.data.bones["neck_01"].head_local).z
    garments = {}
    for name, (asset, _) in OUTFIT[outfit].items():
        path = svc.AssetService.find_asset_absolute_path(f"{asset}/{asset}.mhclo", asset_subdir="clothes")
        if path is None:
            raise FileNotFoundError(f"MPFB garment not found: {asset}")
        obj = svc.HumanService.add_mhclo_asset(path, body, asset_type="Clothes", material_type="MAKESKIN")
        obj.name = name
        garments[obj] = path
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
MAX_BONE_INFLUENCES = 4  # joints per vertex that glTF and three.js skinning read (prompt A8)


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


def vrm_bone_attr(name):
    """VRM 1.0 human bone name (leftUpperArm) -> the VRM add-on's property (left_upper_arm)."""
    return "".join(f"_{c.lower()}" if c.isupper() else c for c in name)


def map_humanoid(spec, rig):
    """Write spec rig.humanoid_map into the VRM add-on's VRM 1.0 humanoid; fail on any error."""
    humanoid = spec["rig"].get("humanoid_map") or {}
    missing = sorted(b for b in humanoid.values() if b not in rig.data.bones)
    if not humanoid or missing:
        raise ValueError(f"{spec['id']}: rig.humanoid_map is empty or names missing bones {missing}")
    ext = rig.data.vrm_addon_extension
    ext.spec_version = "1.0"
    bones = ext.vrm1.humanoid.human_bones
    for human_bone, bone in humanoid.items():
        getattr(bones, vrm_bone_attr(human_bone)).node.bone_name = bone
    errors = list(bones.error_messages())
    if errors:
        raise ValueError(f"VRM humanoid rejected the map: {errors}")
    return len(humanoid)


def skin_garments_to_body(rig, body, garments):
    """Give each garment vertex the bone weights of the body skin under it (A8 fix).

    MPFB's fitted garment weights move the cloth differently from the skin, so posed skin
    slid out through the shirt at the shoulders. Each garment vertex now takes the weights of
    the nearest skin face (inverse-distance mix of its corners), so cloth and skin move together.
    Written by hand: the garments carry shape keys, so a DataTransfer modifier cannot be applied.
    """
    from mathutils.bvhtree import BVHTree

    deform = [b.name for b in rig.data.bones if b.use_deform]
    body_columns = {g.index: g.name for g in body.vertex_groups if g.name in deform}
    body_weights = [{body_columns[e.group]: e.weight for e in v.groups if e.group in body_columns and e.weight > 0}
                    for v in body.data.vertices]
    body_group = body.vertex_groups["body"].index
    skin = {v.index for v in body.data.vertices if any(g.group == body_group and g.weight > 0.5 for g in v.groups)}
    shaped = [p for p, _ in shaped_vertices(body)]
    faces = [tuple(p.vertices) for p in body.data.polygons if all(i in skin for i in p.vertices)]
    tree = BVHTree.FromPolygons(shaped, faces)
    changed = {}
    for garment in garments:
        points = [p for p, _ in shaped_vertices(garment)]
        mixed = []
        for point in points:
            _, _, face_index, _ = tree.find_nearest(point)
            corners = faces[face_index]
            inverse = [1.0 / max((shaped[i] - point).length, 1e-6) for i in corners]
            total = sum(inverse)
            weights = {}
            for i, share in zip(corners, inverse):
                for bone, weight in body_weights[i].items():
                    weights[bone] = weights.get(bone, 0.0) + weight * share / total
            mixed.append(weights)
        for group in [g for g in garment.vertex_groups if g.name in deform]:
            garment.vertex_groups.remove(group)
        groups = {}
        for index, weights in enumerate(mixed):
            for bone, weight in weights.items():
                if bone not in groups:
                    groups[bone] = garment.vertex_groups.new(name=bone)
                groups[bone].add([index], weight, "REPLACE")
        changed[garment.name] = len(mixed)
    return changed


def _deform_weights(obj, deform):
    """Dense (vertices x deform bones) weights of `obj`."""
    column = {g.index: deform.index(g.name) for g in obj.vertex_groups if g.name in deform}
    weights = np.zeros((len(obj.data.vertices), len(deform)))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group in column:
                weights[v.index, column[g.group]] = g.weight
    return weights


def _write_weights(obj, deform, weights, rows):
    """Write `weights` rows `rows` back into the deform-bone vertex groups of `obj`."""
    groups = {g.name: g for g in obj.vertex_groups if g.name in deform}
    for j, name in enumerate(deform):
        column = weights[rows, j]
        if name not in groups and (column > 0).any():
            groups[name] = obj.vertex_groups.new(name=name)
        if name not in groups:
            continue
        keep, drop = rows[column > 0], rows[column <= 0]
        if len(drop):
            groups[name].remove([int(i) for i in drop])
        for i, w in zip(keep, column[column > 0]):
            groups[name].add([int(i)], float(w), "REPLACE")


def source_weights(body, deform):
    """The body's MPFB deform weights: stored on the mesh the first time, restored after that,
    so joint smoothing always starts from the same weights and a rerun gives the same file."""
    stored = body.data.get(SOURCE_WEIGHTS_PROP)
    if stored is None:
        weights = _deform_weights(body, deform)
        body.data[SOURCE_WEIGHTS_PROP] = json.dumps(
            {name: [[int(i), round(float(weights[i, j]), 6)] for i in np.flatnonzero(weights[:, j])]
             for j, name in enumerate(deform) if weights[:, j].any()})
        return weights
    weights = np.zeros((len(body.data.vertices), len(deform)))
    for name, pairs in json.loads(stored).items():
        for i, w in pairs:
            weights[i, deform.index(name)] = w
    _write_weights(body, deform, weights, np.arange(len(weights)))
    return weights


def smooth_joint_weights(rig, obj, recipe, weights=None, max_bones=MAX_BONE_INFLUENCES):
    """Average each vertex's bone weights with its neighbours' near the recipe's joints.

    `recipe` is one entry of weight_smoothing in specs/correctives.yaml. Returns vertices changed.
    """
    deform = [b.name for b in rig.data.bones if b.use_deform]
    weights = _deform_weights(obj, deform) if weights is None else weights.copy()
    rest = np.array([p for p, _ in shaped_vertices(obj)])
    strength = np.zeros(len(rest))
    for bone, radius in recipe["radius"].items():
        for side in ("l", "r"):
            head = np.array(rig.data.bones[f"{bone}_{side}"].head_local)
            fade = np.clip((radius - np.linalg.norm(rest - head, axis=1)) / (radius * 0.4), 0.0, 1.0)
            strength = np.maximum(strength, fade)
    rows = np.flatnonzero(strength > 0)
    neighbours = vertex_neighbours(obj.data)
    ring = [sorted(neighbours[i]) or [i] for i in rows]
    share = (0.5 * strength[rows])[:, None]
    for _ in range(recipe["iterations"]):
        mean = np.array([weights[n].mean(axis=0) for n in ring])
        weights[rows] = (1 - share) * weights[rows] + share * mean
    order = np.argsort(-weights[rows], axis=1)
    trimmed = weights[rows]
    np.put_along_axis(trimmed, order[:, max_bones:], 0.0, axis=1)
    weights[rows] = trimmed / np.maximum(trimmed.sum(axis=1, keepdims=True), 1e-9)
    _write_weights(obj, deform, weights, rows)
    return len(rows)


TWIST_CONSTRAINT = "Twist"


def twist_name(bone, side):
    return f"{bone}_twist_01_{side}"


def add_twist_bones(rig, recipe):
    """Add the twist bones of specs/correctives.yaml `twist_bones` and their roll constraints.

    Each is a deform bone on the outer half of its parent, with the parent's roll, so its Y axis
    is the parent's. The Copy Rotation settings are the ones the VRM add-on exports as a roll
    constraint. Rerunning keeps the bones and replaces the constraints. Returns the bone names.
    """
    wanted = [(bone, side) for bone in recipe for side in ("l", "r")
              if twist_name(bone, side) not in rig.data.bones]
    if wanted:
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        for bone, side in wanted:
            parent = rig.data.edit_bones[f"{bone}_{side}"]
            twist = rig.data.edit_bones.new(twist_name(bone, side))
            twist.head, twist.tail, twist.roll = parent.head.lerp(parent.tail, 0.5), parent.tail, parent.roll
            twist.parent, twist.use_connect, twist.use_deform = parent, False, True
        bpy.ops.object.mode_set(mode="OBJECT")
    names = []
    for bone, entry in recipe.items():
        for side in ("l", "r"):
            pose_bone = rig.pose.bones[twist_name(bone, side)]
            for old in list(pose_bone.constraints):
                pose_bone.constraints.remove(old)
            roll = pose_bone.constraints.new("COPY_ROTATION")
            roll.name, roll.target, roll.subtarget = TWIST_CONSTRAINT, rig, f"{entry['source']}_{side}"
            roll.use_x, roll.use_y, roll.use_z = False, True, False
            roll.mix_mode, roll.owner_space, roll.target_space = "ADD", "LOCAL", "LOCAL"
            roll.euler_order = "YXZ"  # Y first: the roll about the bone, then the swing
            roll.influence = entry["share"]
            names.append(pose_bone.name)
    bpy.context.view_layer.update()
    return names


def split_twist_weights(rig, obj, recipe):
    """Move `obj`'s weight on each twisted bone to its twist bone along the bone's length."""
    deform = [b.name for b in rig.data.bones if b.use_deform]
    weights = _deform_weights(obj, deform)
    rest = np.array([p for p, _ in shaped_vertices(obj)])
    changed = np.zeros(len(rest), dtype=bool)
    for bone, entry in recipe.items():
        low, high = entry["ramp"]
        for side in ("l", "r"):
            parent = rig.data.bones[f"{bone}_{side}"]
            head = np.array(rig.matrix_world @ parent.head_local)
            along = np.array(rig.matrix_world @ parent.tail_local) - head
            t = np.clip(((rest - head) @ along) / (along @ along), 0.0, 1.0)
            share = np.clip((t - low) / (high - low), 0.0, 1.0)
            share = share * share * (3 - 2 * share)
            i, j = deform.index(parent.name), deform.index(twist_name(bone, side))
            moved = weights[:, i] * share
            weights[:, j] += moved
            weights[:, i] -= moved
            changed |= moved > 0
    rows = np.flatnonzero(changed)
    _write_weights(obj, deform, weights, rows)
    return len(rows)


def covered_by_cloth(trees, point, normal):
    """Skin the cloth hides: near_cloth, or cloth straight out along the normal from the skin
    point itself. near_cloth starts its ray 1 mm out, which is already past cloth lying closer
    than that, so skin just under the shirt read as uncovered. An opening still reads as
    uncovered: the ray leaves through it without meeting cloth."""
    if near_cloth(trees, point, normal):
        return True
    return any(t.ray_cast(point, normal, HIDE_RAY_M)[0] is not None for t in trees)


def cloth_side(trees, point):
    """(distance, side) to the nearest garment surface: side < 0 is under the cloth."""
    best = None
    for tree in trees:
        loc, normal, _, dist = tree.find_nearest(point)
        if loc is not None and (best is None or dist < best[0]):
            best = (dist, (point - loc).dot(normal))
    return best or (math.inf, 1.0)


def fit_under_outfit(spec, rig, body):
    """A8: make the mask and the skin under the outfit hold in every MO-RIG-TEST pose. Rerun replaces.

    A mask made at rest cannot be right in every pose: cloth slides off masked skin (a hole) and
    visible skin near an opening comes through the cloth. Starting from the mask step's result
    (REST_MASK), each round poses the 12 tests and
    - unmasks hidden skin, and one ring round it, that no cloth covers in some pose;
    - finds visible skin under the outfit that is outside the cloth or within FIT_CLEAR_M under
      it in some pose, and moves it inward along its rest normal by what it lacks. The
      HEM_RINGS of skin by each opening are left out: they show at the hem by design.
    The move is spread to neighbours, fades out over FIT_FADE_RINGS by each opening and is kept
    in the always-on shape key FIT_KEY. Uses the tests rig_check.py reports with.
    """
    from mathutils.bvhtree import BVHTree

    mesh, groups, scene = body.data, body.vertex_groups, bpy.context.scene
    if body.matrix_world != Matrix.Identity(4):
        raise ValueError("Body is not at the world origin; the fit assumes it is")
    garments = outfit_garments(spec)
    footprint = garment_footprint(body, garments)
    neighbours = vertex_neighbours(mesh)

    def members(name):
        index = groups[name].index
        return {v.index for v in mesh.vertices if any(g.group == index and g.weight > 0.5 for g in v.groups)}

    skin = members("body")
    if REST_MASK not in groups:  # a file masked before the fit existed
        groups.new(name=REST_MASK).add(sorted(members("Delete.outfit")), 1.0, "REPLACE")
    hidden = members(REST_MASK)
    fade, ring = np.ones(len(mesh.vertices)), skin - footprint
    seen = set(ring)
    for step in range(FIT_FADE_RINGS + 1):  # 0 on bare skin, rising to 1 past the fade rings
        fade[list(ring)] = step / (FIT_FADE_RINGS + 1)
        ring = {j for i in ring for j in neighbours[i]} - seen
        seen |= ring

    old = mesh.shape_keys.key_blocks.get(FIT_KEY)
    if old:
        body.shape_key_remove(old)
    key = body.shape_key_add(name=FIT_KEY, from_mix=False)
    key.value = 1.0
    basis = np.empty(len(mesh.vertices) * 3)
    key.relative_key.data.foreach_get("co", basis)
    basis = basis.reshape(-1, 3)

    action = bpy.data.actions.get("MO-RIG-TEST")
    if action is None:
        raise ValueError("MO-RIG-TEST is not in the file; the fit needs the test poses")
    rig.animation_data_create()
    rig.animation_data.action = action
    if hasattr(rig.animation_data, "action_slot") and action.slots:
        rig.animation_data.action_slot = action.slots[0]
    frames = {m.name: m.frame for m in action.pose_markers}
    start_frame = scene.frame_current  # put back at the end: the file should not be saved on another frame
    scene.frame_set(frames["a_pose"])
    inward = -np.array([normal for _, normal in shaped_vertices(body)])  # at rest, before any move
    hem = skin - footprint
    for _ in range(HEM_RINGS):
        hem |= {j for i in hem for j in neighbours[i]}
    watched = sorted(footprint - hidden - hem)

    def applied(depth):
        spread = depth.copy()
        for _ in range(FIT_FADE_RINGS):  # carry each move to its neighbours so the skin stays smooth
            mean = np.array([spread[list(neighbours[i])].mean() if neighbours[i] else 0.0 for i in range(len(spread))])
            spread = np.maximum(spread, mean)
        return spread * fade

    depth, rounds = np.zeros(len(mesh.vertices)), []
    for _ in range(FIT_ROUNDS + 1):
        if "Delete.outfit" in groups:
            groups.remove(groups["Delete.outfit"])
        groups.new(name="Delete.outfit").add(sorted(hidden), 1.0, "REPLACE")
        move = applied(depth)
        if move.max() > FIT_MAX_M:
            raise ValueError(f"fit under outfit: skin would move {move.max() * 1000:.1f} mm, over the "
                             f"{FIT_MAX_M * 1000:.0f} mm limit; rounds so far: {rounds}")
        key.data.foreach_set("co", (basis + inward * move[:, None]).ravel())
        mesh.update()
        exposed, bare, need = set(), set(), np.zeros(len(mesh.vertices))
        with render_subdivision(garments):
            for frame in frames.values():
                scene.frame_set(frame)
                points = shaped_vertices(body)
                graph = bpy.context.evaluated_depsgraph_get()
                trees = [BVHTree.FromObject(g, graph) for g in garments]
                exposed |= {i for i in hidden if not covered_by_cloth(trees, *points[i])}
                for i in watched:
                    point, normal = points[i]
                    distance, side = cloth_side(trees, point)
                    if side > 0:  # outside the nearest cloth, and none over it
                        if distance < POKE_DEPTH_M and not any(
                                t.ray_cast(point + normal * 0.001, normal, HIDE_RAY_M)[0] is not None
                                for t in trees):
                            # Cloth just behind the skin: it has come through and can go back under.
                            # None behind it: the opening has slid past this skin, which is bare here.
                            behind = [h[3] for h in (t.ray_cast(point, -normal, FIT_MAX_M) for t in trees)
                                      if h[0] is not None]
                            if behind:
                                need[i] = max(need[i], min(behind) + FIT_CLEAR_M)
                            else:
                                bare.add(i)
                    elif distance < FIT_CLEAR_M:
                        need[i] = max(need[i], FIT_CLEAR_M - distance)
        rounds.append({"exposed": len(exposed), "too_close": int((need > 0).sum()),
                       "through": int((need > FIT_CLEAR_M).sum()), "bare_past_opening": len(bare),
                       "max_need_mm": round(float(need.max()) * 1000, 2)})
        if not exposed and not need.any():
            break
        if len(rounds) > FIT_ROUNDS:
            break  # reported as not settled; rig_check.py shows what is left
        hidden -= exposed | {j for i in exposed for j in neighbours[i]}
        watched = sorted(footprint - hidden - hem)
        depth += need
    scene.frame_set(start_frame)
    move = applied(depth)
    # Settled: no hole and no skin through the cloth. Skin still within FIT_CLEAR_M under the cloth
    # is margin, not a defect, and shrinks each round without always reaching zero.
    return {"rounds": rounds, "settled": not exposed and not (need > FIT_CLEAR_M).any(),
            "unmasked": len(members(REST_MASK) - hidden), "hidden": len(hidden),
            "moved_vertices": int((move > 1e-6).sum()), "max_move_mm": round(float(move.max()) * 1000, 2)}


def limit_influences(rig, max_bones=MAX_BONE_INFLUENCES):
    """Keep each vertex's strongest `max_bones` bone weights and renormalise them to 1.

    Web skinning (glTF, three.js) reads 4 joints per vertex; doing it here means the file we
    pose-test is the one that ships. Only groups named after deform bones are touched, so
    MPFB's mask and pin groups stay as they are. Returns vertices changed per object.
    """
    deform = {b.name for b in rig.data.bones if b.use_deform}
    changed = {}
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not any(m.type == "ARMATURE" and m.object == rig for m in obj.modifiers):
            continue
        groups = {g.index: g for g in obj.vertex_groups if g.name in deform}
        count = 0
        for vertex in obj.data.vertices:
            weights = sorted(((e.weight, e.group) for e in vertex.groups if e.group in groups and e.weight > 0),
                             reverse=True)
            total = sum(w for w, _ in weights[:max_bones])
            needs_norm = weights and abs(total - 1.0) > 1e-4
            if len(weights) <= max_bones and not needs_norm:
                continue
            for _, group in weights[max_bones:]:
                groups[group].remove([vertex.index])
            for weight, group in weights[:max_bones]:
                groups[group].add([vertex.index], weight / total, "REPLACE")
            count += 1
        changed[obj.name] = count
    return changed


def rig_test_action(rig):
    """MO-RIG-TEST: the 12 A8 poses, one every POSE_FRAMES, with a marker per pose.

    Stored with a fake user and left unassigned, so the rig stays at rest in the file.
    """
    old = bpy.data.actions.get("MO-RIG-TEST")
    if old:
        bpy.data.actions.remove(old)
    rig.animation_data_create()
    rig.animation_data.action = None
    channel = "rotation_quaternion" if rig.pose.bones[0].rotation_mode == "QUATERNION" else "rotation_euler"
    for name, frame in rig_poses.pose_frames().items():
        rig_poses.apply(rig, rig_poses.POSES[name])
        for bone in rig.pose.bones:
            bone.keyframe_insert(channel, frame=frame, group=bone.name)
            bone.keyframe_insert("location", frame=frame, group=bone.name)
    action = rig.animation_data.action
    action.name = "MO-RIG-TEST"
    action.use_fake_user = True
    for name, frame in rig_poses.pose_frames().items():
        action.pose_markers.new(name).frame = frame
    rig.animation_data.action = None
    rig_poses.reset(rig)
    return action


def add_rig_test(spec, hair_style=None):
    """A8: VRM humanoid map from the spec and the 12-pose action MO-RIG-TEST. Rerun replaces."""
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mapped = map_humanoid(spec, rig)
    body = bpy.data.objects["Body"]
    twists = correctives.recipe().get("twist_bones", {})
    # No action while the weights are set: adding a bone goes through edit mode, which puts an
    # assigned action's pose back, and every weight step below measures the body at rest.
    if rig.animation_data:
        rig.animation_data.action = None
    twist_bones = add_twist_bones(rig, twists)
    rig_poses.reset(rig)
    deform = [b.name for b in rig.data.bones if b.use_deform]
    smoothing = correctives.recipe().get("weight_smoothing", {})
    smoothed = {"Body": smooth_joint_weights(rig, body, smoothing["Body"], source_weights(body, deform))}
    twisted = split_twist_weights(rig, body, twists)  # before the garments copy the body's weights
    reskinned = skin_garments_to_body(rig, body, outfit_garments(spec))
    for garment in outfit_garments(spec):
        if garment.name in smoothing:
            smoothed[garment.name] = smooth_joint_weights(rig, garment, smoothing[garment.name])
    limited = limit_influences(rig)
    corrected = correctives.build(spec)  # after the weights are final: keys are built from them
    action = rig_test_action(rig)
    fitted = fit_under_outfit(spec, rig, body)  # last: it reads the poses with the correctives on
    _, blend = paths(spec, hair_style)
    return {"blend": cv.save_blend_safely(str(blend)), "humanoid_bones": mapped, "twist_bones": twist_bones,
            "twist_weighted": twisted, "bones": len(rig.data.bones), "garments_reskinned": reskinned,
            "influences_limited": limited, "weights_smoothed": smoothed, "correctives": corrected, "fit": fitted,
            "action": action.name, "poses": [m.name for m in action.pose_markers],
            "frames": [int(v) for v in action.frame_range]}


def add_correctives(spec, hair_style=None):
    """A8: rebuild the pose correctives only, on a file whose rig step has run."""
    corrected = correctives.build(spec)
    _, blend = paths(spec, hair_style)
    return {"blend": cv.save_blend_safely(str(blend)), "correctives": corrected}


def refit_outfit(spec, hair_style=None):
    """A8: rerun the fit under the outfit only, on a file whose rig step has run."""
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    fitted = fit_under_outfit(spec, rig, bpy.data.objects["Body"])
    _, blend = paths(spec, hair_style)
    return {"blend": cv.save_blend_safely(str(blend)), "fit": fitted}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    spec = cv.require_spec(argv[argv.index("--id") + 1])
    hair_style = argv[argv.index("--hair") + 1] if "--hair" in argv else None
    if "--save-as" in argv:
        global SAVE_AS
        SAVE_AS = str(Path(argv[argv.index("--save-as") + 1]).resolve())
    if "--only" in argv:  # one step on the open file, e.g. "face" for A6
        steps = {"hair": rebuild_hair, "mask": remask_outfit, "face": add_face_shapes, "visemes": add_visemes,
                 "rig": add_rig_test, "correctives": add_correctives, "fit": refit_outfit}
        print(steps[argv[argv.index("--only") + 1]](spec, hair_style))
        return
    print(build_base(spec, hair_style))
    print(apply_materials(spec, hair_style))
    print(add_face_shapes(spec, hair_style))
    print(add_visemes(spec, hair_style))
    print(add_rig_test(spec, hair_style))


if __name__ == "__main__":
    main()
