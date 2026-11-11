"""A6/A7 check: labelled contact sheet of face shapes at 1.0, plus three measured tests.

    blender AV-01_Amara.blend --background --python face_sheet.py -- --id AV-01 --out <folder> [--set visemes|all]

Renders the rest face first, then each shape (the spec's ARKit set by default, "all" for 52),
close up from the front. Tests: every *Left shape against its *Right partner reflected across
x = 0; no shape moves a vertex below the head; lip vertices inside the Teeth mesh per mouth
shape, against the rest count. Nothing is saved to the .blend.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import conventions as cv  # noqa: E402

W = 320
COLUMNS = 5
HEAD_LIMIT = 0.82  # same rule as qa/check_asset.py: nothing below 82% of the height may move
MOUTH_KEYS = tuple(n for n in cv.ARKIT_52 if n.startswith(("mouth", "jaw")) or n == "cheekPuff")


def shape_names(spec, which):
    if which == "visemes":
        return list(cv.VISEMES_15)
    return list(cv.ARKIT_52) if which == "all" else list(cv.arkit_names(spec))


def set_shape(name):
    """Set one shape to 1.0 on every mesh that has it; everything else to 0."""
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks[1:]:
                if key.name in cv.ARKIT_52 or key.name in cv.VISEMES_15:
                    key.value = 1.0 if key.name == name else 0.0


def mirror_errors(body, names):
    """Largest mismatch in mm between each Left shape and its mirrored Right partner."""
    keys = body.data.shape_keys.key_blocks
    basis = np.array([v.co for v in keys[0].data])
    tree = KDTree(len(basis))
    for i, co in enumerate(basis):
        tree.insert(co, i)
    tree.balance()
    mirror = np.array([tree.find((-co[0], co[1], co[2]))[1] for co in basis])
    flip = np.array([-1.0, 1.0, 1.0])
    errors = {}
    for left in [n for n in names if n.endswith("Left")]:
        right = left[:-4] + "Right"
        if right not in keys or left not in keys:
            continue
        d_left = np.array([v.co for v in keys[left].data]) - basis
        d_right = np.array([v.co for v in keys[right].data]) - basis
        errors[left[:-4]] = round(float(np.abs(d_left - d_right[mirror] * flip).max()) * 1000 * body.scale[0], 3)
    return errors


def below_head(body, names):
    """Shapes that move any vertex below the head."""
    keys = body.data.shape_keys.key_blocks
    basis = np.array([v.co for v in keys[0].data])
    low = basis[:, 2] < basis[:, 2].max() * HEAD_LIMIT
    leaking = []
    for name in names:
        if name in keys:
            delta = np.linalg.norm(np.array([v.co for v in keys[name].data]) - basis, axis=1)
            if np.any(low & (delta > 1e-4)):
                leaking.append(name)
    return leaking


def lips_inside_teeth(body, teeth, names):
    """Lip vertices inside the Teeth mesh at rest and per mouth shape at 1.0 (Teeth follows)."""
    group = body.vertex_groups["lips"].index
    lips = [v.index for v in body.data.vertices if any(g.group == group and g.weight > 0.5 for g in v.groups)]
    keys = body.data.shape_keys.key_blocks
    teeth_keys = teeth.data.shape_keys.key_blocks if teeth.data.shape_keys else {}
    graph = bpy.context.evaluated_depsgraph_get()
    to_teeth = teeth.matrix_world.inverted() @ body.matrix_world

    def count(name):
        if name:
            keys[name].value = 1.0
            if name in teeth_keys:
                teeth_keys[name].value = 1.0
        bpy.context.view_layer.update()
        graph.update()
        tree = BVHTree.FromObject(teeth, graph)
        data = keys[name].data if name else keys[0].data  # key data, so the MASK modifier cannot shift indices
        inside = 0
        for index in lips:
            point = to_teeth @ data[index].co
            hit = tree.find_nearest(point)
            if hit[0] is not None and (hit[1] @ (point - hit[0])) < 0:
                inside += 1
        if name:
            keys[name].value = 0.0
            if name in teeth_keys:
                teeth_keys[name].value = 0.0
        return inside

    rest = count(None)
    return {"rest": rest, **{n: count(n) for n in names if n in MOUTH_KEYS and n in keys}}


def stage(rig):
    scene = bpy.context.scene
    head = rig.matrix_world @ rig.data.bones["head"].head_local
    target = head + Vector((0, 0, 0.09))
    for n, loc, e, sz in (("key", (-0.5, -0.9, 0.35), 30, 0.6), ("fill", (0.6, -0.8, 0.1), 12, 0.8)):
        light = bpy.data.lights.new(n, "AREA")
        light.energy, light.size, light.use_temperature, light.temperature = e, sz, True, 5600
        obj = bpy.data.objects.new(n, light)
        scene.collection.objects.link(obj)
        obj.location = target + Vector(loc)
        obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("grey")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.3, 0.3, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.4
    scene.world = world
    camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 85
    camera.location = target + Vector((0, -0.95, 0))
    camera.rotation_euler = (math.pi / 2, 0, 0)
    label = bpy.data.objects.new("label", bpy.data.curves.new("label", "FONT"))
    scene.collection.objects.link(label)
    label.data.size = 0.018
    label.data.align_x = "CENTER"
    label.location = target + Vector((0, -0.5, -0.075))  # inside the frame's lower edge
    label.rotation_euler = (math.pi / 2, 0, 0)
    ink = bpy.data.materials.new("ink")
    ink.use_nodes = True
    nodes = ink.node_tree.nodes
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value = (1, 1, 1, 1)
    ink.node_tree.links.new(emit.outputs[0], nodes["Material Output"].inputs[0])
    label.data.materials.append(ink)
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = W
    return label


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    spec = cv.require_spec(argv[argv.index("--id") + 1])
    out = Path(argv[argv.index("--out") + 1]).resolve()  # Blender reads relative paths its own way
    which = argv[argv.index("--set") + 1] if "--set" in argv else "arkit"
    out.mkdir(parents=True, exist_ok=True)
    body = bpy.data.objects["Body"]
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    names = shape_names(spec, which)
    have = {k.name for k in body.data.shape_keys.key_blocks}
    missing = [n for n in names if n not in have]
    print("MIRROR_MM", mirror_errors(body, names) if which != "visemes" else {})
    print("BELOW_HEAD", below_head(body, names))
    print("LIPS_INSIDE_TEETH", lips_inside_teeth(body, bpy.data.objects["Teeth"], names))
    print("MISSING", missing)

    label = stage(rig)
    scene = bpy.context.scene
    tiles = []
    for name in ["rest"] + [n for n in names if n in have]:
        set_shape(name)
        label.data.body = name
        scene.render.filepath = str(out / f"{which}_{name}.png")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        tiles.append(np.array(image.pixels[:], dtype=np.float32).reshape(W, W, 4))
        bpy.data.images.remove(image)
    while len(tiles) % COLUMNS:
        tiles.append(np.zeros((W, W, 4), dtype=np.float32))
    rows = [np.concatenate(tiles[i:i + COLUMNS], axis=1) for i in range(0, len(tiles), COLUMNS)]
    sheet = np.concatenate(rows[::-1], axis=0)  # Blender pixels start bottom-left
    image = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], alpha=False)
    image.pixels.foreach_set(sheet.ravel())
    image.filepath_raw = str(out / f"{which}_sheet.png")
    image.file_format = "PNG"
    image.save()
    print("SHEET", image.filepath_raw)


main()
