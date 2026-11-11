"""A5 check: render the dressed avatar in rest, arms up, arms crossed and hands at chest.

    blender AV-01_Amara.blend --background --python pose_test.py -- --out <folder>

Each pose points bones at world directions, so it works whatever the rig's bone axes are.
Nothing is saved to the .blend.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

W = 512
# bone: world direction the bone should point, upper arm before forearm. _l mirrors to _r.
POSES = {
    "rest": {},
    "arms_up": {"upperarm_l": (0.12, 0.0, 1.0), "lowerarm_l": (0.05, 0.0, 1.0)},
    "arms_crossed": {"upperarm_l": (0.3, -0.55, -0.78), "lowerarm_l": (-1.0, -0.25, 0.1)},
    "hands_at_chest": {"upperarm_l": (0.25, -0.4, -0.88), "lowerarm_l": (-0.45, -0.15, 0.88)},
}


def aim(rig, name, direction):
    pose_bone = rig.pose.bones[name]
    head = pose_bone.matrix.translation.copy()
    current = (pose_bone.matrix.to_3x3() @ Vector((0, 1, 0))).normalized()
    turn = current.rotation_difference(Vector(direction).normalized()).to_matrix().to_4x4()
    pose_bone.matrix = Matrix.Translation(head) @ turn @ Matrix.Translation(-head) @ pose_bone.matrix
    bpy.context.view_layer.update()


def apply(rig, pose):
    for pose_bone in rig.pose.bones:
        pose_bone.matrix_basis.identity()
    bpy.context.view_layer.update()
    for name, direction in pose.items():
        aim(rig, name, direction)
        aim(rig, name.replace("_l", "_r"), (-direction[0], direction[1], direction[2]))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    out = Path(argv[argv.index("--out") + 1])
    out.mkdir(parents=True, exist_ok=True)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    scene = bpy.context.scene
    aim = Vector((0, 0, 1.15))
    for n, loc, e, sz in (("key", (-1.5, -2.2, 2.4), 120, 1.5), ("fill", (1.8, -2.0, 1.4), 45, 2.0)):
        light = bpy.data.lights.new(n, "AREA")
        light.energy, light.size, light.use_temperature, light.temperature = e, sz, True, 5600
        obj = bpy.data.objects.new(n, light)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (aim - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("grey")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.3, 0.3, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.35
    scene.world = world
    camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 60
    camera.location = (0, -2.6, 1.15)
    camera.rotation_euler = (math.pi / 2, 0, 0)
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = W
    tiles = []
    for name, pose in POSES.items():
        apply(rig, pose)
        scene.render.filepath = str(out / f"pose_{name}.png")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        tiles.append(np.array(image.pixels[:], dtype=np.float32).reshape(W, W, 4))
        bpy.data.images.remove(image)
    sheet = np.concatenate(tiles, axis=1)
    image = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], alpha=False)
    image.pixels.foreach_set(sheet.ravel())
    image.filepath_raw = str(out / "pose_sheet.png")
    image.file_format = "PNG"
    image.save()
    print("POSES", list(POSES))


main()
