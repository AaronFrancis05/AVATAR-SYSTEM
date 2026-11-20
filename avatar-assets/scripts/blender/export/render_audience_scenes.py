"""Landing v5 scenes: four audience islands, each a tinted plinth with real props and a device
showing our avatar mid-session. Transparent background with a shadow catcher, so the page can put
an island on any tinted ground or let it break out of a card.

    blender --factory-startup --background --python scripts/blender/export/render_audience_scenes.py -- \
        --props <dir> --hdri <file.hdr> --screens <dir> --out <dir> \
        [--shot hero|education|health|media|service|all] [--samples 64] [--size 1600x1000] [--frames 0]

Aaron, 2026-11-19: broaden past one use case (education and training, health and public info,
media and marketing, customer service) and use free licensed outside assets for a richer look.
Props are Poly Haven models (CC0, see LICENSES.yaml, third_party/polyhaven). The avatars on the
screens are our own renders (AV-01, AV-02) made by tools/design/make_screen_textures.py.

--frames N > 0 renders an N-frame turntable for the shot (a slow orbit and prop bob that loops);
animated renders run on Modal, not the laptop. Stills are fine locally.
Everything is built in memory from this script and never saved.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

PLINTH = {  # deeper versions of the site's tint/* colours, so islands read on the light ground
    "education": "#9DB6EA",
    "health": "#A9C7B2",
    "media": "#E3A68C",
    "service": "#E3C58F",
}
ISLANDS = {  # centre (x, y); camera looks from -y
    "education": (-3.45, 0.55),
    "health": (-1.15, -0.25),
    "media": (1.15, 0.55),
    "service": (3.45, -0.25),
}
R, H = 1.05, 0.22  # plinth radius and height (metres, props are real scale)
BEZEL = "#16191E"
WOOD = "#B98A5E"


def srgb(hexstr):
    c = [int(hexstr[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


def args():
    p = argparse.ArgumentParser()
    p.add_argument("--props", required=True)
    p.add_argument("--hdri", required=True)
    p.add_argument("--screens", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--shot", default="all")
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--size", default="1600x1000")
    p.add_argument("--frames", type=int, default=0)
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:])


def material(name, color, rough=0.55, emit_image=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    if emit_image:
        nt.nodes.remove(bsdf)
        out = nt.nodes["Material Output"]
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(emit_image))
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    else:
        bsdf.inputs["Base Color"].default_value = srgb(color)
        bsdf.inputs["Roughness"].default_value = rough
    return m


def import_asset(props, asset_id, keep=None):
    """Import a Poly Haven glTF under one empty. keep: only meshes whose name contains this
    (some Poly Haven files are packs of variants laid out side by side)."""
    before = set(bpy.data.objects)
    files = sorted((Path(props) / asset_id).glob("*.gltf"))
    bpy.ops.import_scene.gltf(filepath=str(files[0]))
    new = [o for o in bpy.data.objects if o not in before]
    if keep:
        drop = [o for o in new if o.type == "MESH" and keep not in o.name]
        new = [o for o in new if o not in drop]
        for o in drop:
            bpy.data.objects.remove(o)
    root = bpy.data.objects.new(asset_id, None)
    bpy.context.scene.collection.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    return root


def bounds(root):
    bpy.context.view_layer.update()
    pts = []
    for o in [root, *root.children_recursive]:
        if o.type == "MESH":
            pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def place(root, x, y, z, rot=0.0, scale=1.0):
    """Put the asset's footprint centre at (x, y) and its lowest point at z."""
    root.scale = (scale,) * 3
    root.rotation_euler = (0, 0, math.radians(rot))
    root.location = (0, 0, 0)
    lo, hi = bounds(root)
    c = (lo + hi) / 2
    root.location = (x - c.x, y - c.y, z - lo.z)
    return root


def box(name, size, loc, mat, bevel=0.01):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bevel:
        m = o.modifiers.new("bevel", "BEVEL")
        m.width, m.segments = bevel, 3
    o.data.materials.append(mat)
    return o


def device(name, screen_png, w, h, depth, centre, rot, stand=None):
    """A screen device: bezel box, emissive screen just in front, optional stand. Faces -y before rot."""
    group = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(group)
    bez = box(name + "_bezel", (w, depth, h), (0, 0, 0), material(name + "_bz", BEZEL, 0.35), bevel=min(w, h) * 0.06)
    bez.parent = group
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, -depth / 2 - 0.002, 0), rotation=(math.radians(90), 0, 0))
    scr = bpy.context.object
    scr.scale = (w * 0.92, h * 0.92, 1)
    scr.data.materials.append(material(name + "_scr", None, emit_image=screen_png))
    scr.parent = group
    if stand == "pole":
        b = box(name + "_pole", (0.05, 0.05, centre[2]), (0, 0.02, -centre[2] / 2), material(name + "_p", BEZEL, 0.4), 0.01)
        b.parent = group
        f = box(name + "_foot", (0.42, 0.42, 0.03), (0, 0.02, -centre[2] + 0.015), material(name + "_f", BEZEL, 0.4), 0.01)
        f.parent = group
    elif stand == "easel":
        b = box(name + "_leg", (0.04, 0.04, h * 0.9), (0, depth + 0.05, -h * 0.35), material(name + "_l", BEZEL, 0.4), 0.005)
        b.rotation_euler = (math.radians(-18), 0, 0)
        b.parent = group
    group.location = centre
    group.rotation_euler = (math.radians(-8) if stand == "easel" else 0, 0, math.radians(rot))
    return group


def plinth(key):
    x, y = ISLANDS[key]
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=R, depth=H, location=(x, y, H / 2))
    o = bpy.context.object
    o.name = "plinth_" + key
    m = o.modifiers.new("bevel", "BEVEL")
    m.width, m.segments, m.limit_method = 0.035, 4, "ANGLE"
    bpy.ops.object.shade_smooth()
    o.data.materials.append(material("plinth_" + key, PLINTH[key], 0.62))
    return o


def build(props, screens):
    s = Path(screens)
    # education: desk and chair, chalkboard behind, books and a tablet on the desk
    x, y = ISLANDS["education"]
    board = place(import_asset(props, "standing_chalkboard_01"), x + 0.15, y + 0.62, H, rot=0, scale=0.85)
    desk = place(import_asset(props, "SchoolDesk_01"), x - 0.1, y - 0.05, H, rot=12)
    top = bounds(desk)[1].z
    place(import_asset(props, "SchoolChair_01"), x - 0.25, y - 0.62, H, rot=192)
    place(import_asset(props, "book_encyclopedia_set_01"), x - 0.38, y + 0.02, top, rot=80, scale=0.7)
    device("tablet", s / "tablet.png", 0.5, 0.375, 0.025, (x + 0.12, y - 0.06, top + 0.2), 12, stand="easel")
    place(import_asset(props, "alarm_clock_01"), x + 0.62, y - 0.55, H, rot=-30)
    # health: kiosk on a pole, medical box, clipboard, plant
    x, y = ISLANDS["health"]
    device("kiosk", s / "kiosk.png", 0.5, 0.89, 0.06, (x + 0.05, y + 0.15, H + 1.05), -6, stand="pole")
    place(import_asset(props, "medical_box"), x - 0.55, y - 0.35, H, rot=25)
    place(import_asset(props, "clipboard"), x + 0.5, y - 0.5, H, rot=-20)
    place(import_asset(props, "potted_plant_01"), x - 0.55, y + 0.45, H, rot=0)
    # media: presenter monitor on a pole, flood light, video camera, megaphone
    x, y = ISLANDS["media"]
    device("monitor", s / "monitor.png", 0.96, 0.54, 0.05, (x + 0.1, y + 0.35, H + 1.0), 4, stand="pole")
    place(import_asset(props, "flood_lights", keep="floor_double_a"), x - 0.6, y + 0.3, H, rot=35)
    place(import_asset(props, "vintage_video_camera"), x - 0.35, y - 0.45, H, rot=-30, scale=2.6)
    place(import_asset(props, "Megaphone_01"), x + 0.55, y - 0.45, H, rot=60, scale=1.3)
    # service: counter with till, a phone on a stand, a basket of avocados and bananas, plant
    x, y = ISLANDS["service"]
    counter = box("counter", (1.25, 0.5, 0.9), (x, y + 0.25, H + 0.45), material("counter", WOOD, 0.5), 0.02)
    ctop = H + 0.9
    place(import_asset(props, "CashRegister_01"), x - 0.32, y + 0.27, ctop, rot=-8, scale=0.9)
    device("phone", s / "phone.png", 0.16, 0.345, 0.012, (x + 0.33, y + 0.18, ctop + 0.19), -14, stand="easel")
    basket = place(import_asset(props, "wicker_basket_01"), x + 0.45, y - 0.55, H, rot=10)
    btop = bounds(basket)[1].z
    place(import_asset(props, "food_avocado_01"), x + 0.38, y - 0.55, btop - 0.08, rot=0, scale=1.4)
    place(import_asset(props, "bananas"), x + 0.52, y - 0.5, btop - 0.06, rot=40)
    place(import_asset(props, "potted_plant_04"), x - 0.6, y - 0.5, H, rot=0)
    _ = counter


def world_and_lights(hdri):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdri)
    nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = 0.9
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.angle = 2.6, math.radians(6)
    so = bpy.data.objects.new("sun", sun)
    so.rotation_euler = (math.radians(42), math.radians(-18), math.radians(-28))
    sc.collection.objects.link(so)
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    floor = bpy.context.object
    floor.is_shadow_catcher = True


SHOTS = {  # target, distance, elevation deg, azimuth deg (0 = from -y), lens mm
    "hero": ((0.0, 0.1, 0.7), 13.4, 21, 0, 50),
    "education": ((ISLANDS["education"][0], ISLANDS["education"][1], 0.7), 4.6, 22, -18, 50),
    "health": ((ISLANDS["health"][0], ISLANDS["health"][1], 0.85), 4.6, 20, 14, 50),
    "media": ((ISLANDS["media"][0], ISLANDS["media"][1], 0.8), 4.6, 20, -14, 50),
    "service": ((ISLANDS["service"][0], ISLANDS["service"][1], 0.75), 4.6, 22, 18, 50),
}


def camera(shot, frames):
    target, dist, elev, az, lens = SHOTS[shot]
    cam = bpy.data.cameras.new("cam")
    cam.lens = lens
    co = bpy.data.objects.new("cam", cam)
    bpy.context.scene.collection.objects.link(co)
    bpy.context.scene.camera = co
    tgt = bpy.data.objects.new("tgt", None)
    tgt.location = target
    bpy.context.scene.collection.objects.link(tgt)
    tc = co.constraints.new("TRACK_TO")
    tc.target = tgt

    def pose(a):
        e, a = math.radians(elev), math.radians(az + a)
        return Vector(target) + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * dist

    if frames:
        for f in range(1, frames + 2):  # a sine sway that returns to its start: seamless loop
            co.location = pose(6 * math.sin(2 * math.pi * (f - 1) / frames))
            co.keyframe_insert("location", frame=f)
    else:
        co.location = pose(0)


def isolate(shot):
    """Close-ups show one island alone: hide every mesh whose centre is off that island."""
    bpy.context.view_layer.update()
    for o in bpy.data.objects:
        if o.type != "MESH" or o.is_shadow_catcher:
            continue
        if shot not in ISLANDS:
            o.hide_render = False
            continue
        c = sum((o.matrix_world @ Vector(v) for v in o.bound_box), Vector()) / 8
        x, y = ISLANDS[shot]
        o.hide_render = math.hypot(c.x - x, c.y - y) > R + 0.4


def main():
    a = args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        sc.cycles.device = "GPU" if any(d.use for d in prefs.devices) else "CPU"
    except Exception:
        sc.cycles.device = "CPU"
    sc.cycles.samples = a.samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = True
    sc.view_settings.view_transform = "Standard"
    w, h = (int(v) for v in a.size.split("x"))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    world_and_lights(a.hdri)
    for k in ISLANDS:
        plinth(k)
    build(a.props, a.screens)
    out = Path(a.out)
    shots = list(SHOTS) if a.shot == "all" else [a.shot]
    for shot in shots:
        for o in [o for o in bpy.data.objects if o.name in ("cam", "tgt")]:
            bpy.data.objects.remove(o)
        camera(shot, a.frames)
        isolate(shot)
        if a.frames:
            sc.frame_start, sc.frame_end = 1, a.frames
            sc.render.filepath = str(out / shot / "frames" / "####")
            bpy.ops.render.render(animation=True)
        else:
            sc.render.filepath = str(out / f"{shot}.png")
            bpy.ops.render.render(write_still=True)
        print("rendered", shot, flush=True)


main()
