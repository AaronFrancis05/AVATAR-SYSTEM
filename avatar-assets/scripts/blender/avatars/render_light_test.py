"""A3 check: render the avatar head under a 5600 K three-point rig in EEVEE and Cycles.

    blender AV-01_Amara.blend --background --python render_light_test.py -- --out <folder>

Nothing is saved to the .blend; the lights exist only for this run.
"""
import math
import sys

import bpy
from mathutils import Vector

SIZE = 1024
TARGET = Vector((0, 0, 1.5))


def add_light(scene, name, location, energy, size):
    light = bpy.data.lights.new(name, "AREA")
    light.energy, light.size = energy, size
    light.use_temperature, light.temperature = True, 5600
    obj = bpy.data.objects.new(name, light)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (TARGET - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    out = argv[argv.index("--out") + 1]
    scene = bpy.context.scene
    add_light(scene, "key", (-1.2, -1.8, 2.2), 70, 1.2)
    add_light(scene, "fill", (1.5, -1.6, 1.6), 25, 1.6)
    add_light(scene, "rim", (0.3, 1.6, 2.2), 40, 1.0)
    world = bpy.data.worlds.new("grey")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.3, 0.3, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.35
    scene.world = world
    camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 85
    camera.location = (0, -1.1, 1.55)
    camera.rotation_euler = (math.pi / 2, 0, 0)
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    for engine, label in (("BLENDER_EEVEE", "eevee"), ("CYCLES", "cycles")):
        if "--eevee-only" in argv and engine == "CYCLES":
            continue
        scene.render.engine = engine
        if engine == "CYCLES":
            scene.cycles.samples = 64
            scene.cycles.use_denoising = True
        scene.render.filepath = f"{out}/light_test_{label}.png"
        bpy.ops.render.render(write_still=True)


main()
