"""Landing-page hero v3: a studio desk seen from above, as a seamless loop. No avatar in this shot.

    blender --factory-startup --background --python scripts/blender/export/render_desk_scene.py -- \
        --out <dir> [--frames N] [--samples 32] [--size 1600x900] [--still] [--at F] [--push 90]

Aaron, 2026-11-19, after Mobbin's 3D sites (Oryzo first): the hero is an object scene, the avatar
moves further down the page. Everything is built in memory from this script and never saved.

Writes, into --out (the same layout as render_hero_scene.py, so encode_hero_web.py takes both):
    frames/0001.png   the loop, 270 opaque PNGs (9 s at 30 fps); or with --push N, the push-through:
                      frames 1 to N/2 the load intro (high and wide, settling on loop frame 1),
                      frames N/2+1 to N the scroll scrub (loop framing down onto the phone screen,
                      which the page swaps for the live session UI)
    poster.png        the frame given by --at (loop frame 1 by default)
    hero.json         what was rendered, frame count, seconds

The desk, left to right as the camera sees it:
    a warm grey desk top with a blue (#1F4FD8) cutting mat across it; the mat's edge carries a
    printed centimetre ruler (an object's print, not a tiled overlay), its top left corner stays on
    the desk so the headline sits on the light ground;
    a script with a pencil, a consent card, the phone with the live session (LIVE · LUGANDA, a blue
    inset with a voice waveform, captions word by word), a handheld microphone with its cable,
    a roll of gaffer tape, a timecode slate, and tape labels LUGANDA, SWAHILI, ENGLISH.

Motion over one 9 s loop: the camera drifts on whole sine cycles; the captions reveal word by word
while the waveform moves, hold, then clear before the loop ends; the slate claps once and reopens.
Every animated value is equal at loop frames 0 and 270, so the loop has no seam.
The Luganda caption needs the native-speaker check that PLAN.md lists for all Luganda copy.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Euler, Vector

FPS = 30
LOOP = 270  # 9 s

BLUE = "#1F4FD8"
INK = "#14181F"
GROUND = "#F2F4F5"
CAPTION = "#101215"
RED = "#E5322D"
DESK = "#D6D1C7"
TAPE = "#E9E5D8"

LENS = 50
TARGET = Vector((0.035, 0.0, 0.0))
DISTANCE = 0.86
TILT = math.radians(16)  # from straight down, camera on the -y side
DRIFT_X, DRIFT_Y, ROLL = 0.018, 0.010, math.radians(1.2)

CAPTION_WORDS = ["Oli", "otya?", "Nkuyambe", "ntya", "leero?"]
SUBTITLE = "How are you? How can I help today?"
SPEAK = (18, 160)    # frames: waveform active, words revealed across this span
CLEAR = (228, 240)   # captions fade out here, so loop frame 0 shows an empty band
CLAP = (60, 66, 150, 230)  # open -> shut fast, hold shut, reopen slowly, open again


def linear(hex_colour):
    out = []
    for i in (1, 3, 5):
        c = int(hex_colour[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


MATS = {}


def material(name, hex_colour, roughness=0.5, metallic=0.0, emission=0.0):
    key = (name,)
    if key in MATS:
        return MATS[key]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = linear(hex_colour)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission:
        bsdf.inputs["Emission Color"].default_value = linear(hex_colour)
        bsdf.inputs["Emission Strength"].default_value = emission
    MATS[key] = mat
    return mat


def link(obj, parent=None, coll=None):
    (coll or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def rounded_slab(name, w, h, t, r, mat, location=(0, 0, 0), rot_z=0.0, parent=None, soft=0.0, seg=8):
    """A rounded rectangle w x h (x, y), thickness t upward from location.z."""
    r = min(r, w / 2, h / 2)
    ring = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            ring.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    n = len(ring)
    verts = [(x, y, 0.0) for x, y in ring] + [(x, y, t) for x, y in ring]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    for p in mesh.polygons:
        p.use_smooth = False
    obj = link(bpy.data.objects.new(name, mesh), parent)
    obj.location, obj.rotation_euler.z = location, rot_z
    if soft:
        bev = obj.modifiers.new("soft", "BEVEL")
        bev.width, bev.segments, bev.limit_method = soft, 3, "ANGLE"
    return obj


def cylinder(name, radius, depth, mat, location, rotation=(0, 0, 0), verts=48, parent=None, radius2=None):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=radius, radius2=radius if radius2 is None else radius2,
                                    depth=depth, location=(0, 0, 0))
    obj = bpy.context.active_object
    bpy.context.scene.collection.objects.unlink(obj) if obj.name in bpy.context.scene.collection.objects else None
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    obj.name = name
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location, obj.rotation_euler = location, rotation
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


FONTS = {}


def font(kind="sans"):
    if kind not in FONTS:
        folder = Path(bpy.utils.system_resource("DATAFILES", path="fonts"))
        path = folder / ("DejaVuSansMono.woff2" if kind == "mono" else "Inter.woff2")
        try:
            FONTS[kind] = bpy.data.fonts.load(str(path), check_existing=True)
        except (RuntimeError, OSError):
            FONTS[kind] = bpy.data.fonts.get("Bfont Regular") or bpy.data.fonts.load("<builtin>")
    return FONTS[kind]


def text(name, body, size, mat, location, parent=None, align="LEFT", kind="sans", rot_z=0.0, spacing=1.0):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body, curve.size, curve.align_x = body, size, align
    curve.font = font(kind)
    curve.space_character = spacing
    curve.extrude = 0.0
    obj = link(bpy.data.objects.new(name, curve), parent)
    obj.data.materials.append(mat)
    obj.location, obj.rotation_euler.z = location, rot_z
    return obj


# ---------------------------------------------------------------- the props

def desk_and_mat():
    desk = rounded_slab("desk", 3.0, 2.0, 0.03, 0.0, material("desk", DESK, 0.62), (0, 0, -0.03))
    mat = rounded_slab("mat", 0.92, 0.62, 0.003, 0.012, material("mat", BLUE, 0.78), (0.17, -0.155, 0.0),
                       rot_z=math.radians(-3), soft=0.0008)
    white = material("mat_print", "#F4F6FA", 0.7)
    z = 0.0031
    # a centimetre ruler printed along the mat's top and left edges, inside a 12 mm margin
    for i in range(0, 89):
        major = i % 10 == 0
        mid = i % 5 == 0
        length = 0.016 if major else 0.011 if mid else 0.007
        x = -0.44 + i * 0.01
        box = rounded_slab(f"tick_t{i}", 0.0012, length, 0.0002, 0.0, white, (x, 0.31 - 0.012 - length / 2, z), parent=mat)
        if major and i:
            text(f"tick_n{i}", str(i), 0.0085, white, (x + 0.002, 0.31 - 0.034, z), parent=mat, kind="mono")
    for j in range(0, 59):
        major = j % 10 == 0
        length = 0.016 if major else 0.011 if j % 5 == 0 else 0.007
        y = 0.31 - 0.012 - j * 0.01
        rounded_slab(f"tick_l{j}", length, 0.0012, 0.0002, 0.0, white, (-0.46 + 0.012 + length / 2, y, z), parent=mat)
    # the mat's own small print, bottom left inside the ruler
    text("mat_label", "STUDIO MAT  A2  ·  CM", 0.008, white, (-0.42, 0.2, z), parent=mat, kind="mono", spacing=1.1)
    return desk, mat


def phone(screen_words):
    body_mat = material("phone_body", "#C8CBD0", 0.28, metallic=1.0)
    glass = material("phone_glass", "#0A0C0F", 0.06)
    w, h, t = 0.0716, 0.1536, 0.0082
    root = bpy.data.objects.new("phone", None)
    link(root)
    root.location = (0.066, -0.012, 0.0031)
    root.rotation_euler.z = math.radians(-11)
    rounded_slab("phone_shell", w, h, t, 0.0105, body_mat, (0, 0, 0), parent=root, soft=0.0012)
    rounded_slab("phone_front", w - 0.0012, h - 0.0012, 0.0004, 0.0099, glass, (0, 0, t), parent=root)
    sz = t + 0.00042
    sw, sh = w - 0.0066, h - 0.0066  # screen area inside the black border

    def panel(name, hx, wy, ww, hh, colour, r=0.0, strength=1.0, dz=0.0):
        return rounded_slab(name, ww, hh, 0.00005, r, material(name, colour, 0.4, emission=strength),
                            (hx, wy, sz + dz), parent=root)

    panel("scr_ground", 0, 0, sw, sh, GROUND, r=0.0082, strength=0.9)
    top = sh / 2
    # status row: LIVE marker and language
    panel("scr_live_dot", -sw / 2 + 0.0062, top - 0.0105, 0.0026, 0.0026, RED, r=0.0013, strength=1.4, dz=0.00006)
    text("scr_live", "LIVE  ·  LUGANDA", 0.0029, material("scr_ink", INK, 0.5, emission=0.9),
         (-sw / 2 + 0.0085, top - 0.0115, sz + 0.00007), parent=root, spacing=1.08)
    text("scr_ai", "AI", 0.0026, material("scr_ink", INK, 0.5, emission=0.9),
         (sw / 2 - 0.0058, top - 0.0114, sz + 0.00007), parent=root, align="RIGHT")
    # the interpreter inset: a flat blue field with the voice waveform
    inset_h = 0.072
    inset_y = top - 0.0175 - inset_h / 2
    panel("scr_inset", 0, inset_y, sw - 0.0084, inset_h, BLUE, r=0.004, strength=0.95, dz=0.00006)
    bars = []
    white = material("scr_white", "#FFFFFF", 0.4, emission=1.0)
    count = 17
    for i in range(count):
        x = (i - (count - 1) / 2) * 0.0029
        bar = rounded_slab(f"scr_bar{i}", 0.0016, 1.0, 0.00004, 0.0, white, (x, inset_y, sz + 0.00012), parent=root)
        bar.scale.y = 0.003
        bars.append(bar)
    text("scr_state", "Speaking", 0.0029, white, (-sw / 2 + 0.0085, inset_y - inset_h / 2 + 0.0045, sz + 0.00012),
         parent=root)
    # caption band
    band_h = 0.034
    band_y = -sh / 2 + 0.0105 + band_h / 2
    panel("scr_band", 0, band_y, sw - 0.0084, band_h, CAPTION, r=0.003, strength=0.9, dz=0.00006)
    words, x = [], -sw / 2 + 0.0082
    line_y = band_y + 0.0062
    for i, word in enumerate(screen_words):
        obj = text(f"scr_w{i}", word, 0.0052, white, (x, line_y, sz + 0.00012), parent=root)
        bpy.context.view_layer.update()
        advance = obj.dimensions.x + 0.0016
        if x + advance > sw / 2 - 0.006:  # wrap onto the second line
            x = -sw / 2 + 0.0082
            line_y -= 0.0072
            obj.location = (x, line_y, sz + 0.00012)
        x += advance
        words.append(obj)
    sub = text("scr_sub", SUBTITLE, 0.0026, material("scr_grey", "#A7ADB6", 0.5, emission=0.9),
               (-sw / 2 + 0.0082, band_y - band_h / 2 + 0.0042, sz + 0.00012), parent=root)
    # the talk button
    panel("scr_talk", 0, -sh / 2 + 0.0055 + band_h + 0.011, 0.034, 0.0072, INK, r=0.0036, strength=0.9, dz=0.00006)
    text("scr_talk_t", "Hold to talk", 0.0026, white, (0, -sh / 2 + 0.0055 + band_h + 0.0102, sz + 0.00012),
         parent=root, align="CENTER")
    return root, bars, words, sub


def microphone():
    ink = material("mic_ink", "#1B1E23", 0.42)
    metal = material("mic_metal", "#9097A0", 0.32, metallic=1.0)
    grille = material("mic_grille", "#5E646C", 0.55, metallic=1.0)
    root = bpy.data.objects.new("mic", None)
    link(root)
    root.location = (0.262, 0.102, 0.0031)
    root.rotation_euler.z = math.radians(152)
    r = 0.0175
    lie = (0, math.radians(90), 0)  # cylinders along local x
    cylinder("mic_handle", r * 0.78, 0.15, ink, (-0.02, 0, r), lie, parent=root, radius2=r)
    cylinder("mic_collar", r * 1.08, 0.018, metal, (0.064, 0, r), lie, parent=root)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.029, location=(0, 0, 0))
    head = bpy.context.active_object
    head.name = "mic_head"
    head.data.materials.append(grille)
    for p in head.data.polygons:
        p.use_smooth = True
    head.parent = root
    head.location = (0.096, 0, 0.029)
    head.scale = (1.05, 1.0, 1.0)
    # wire rings over the grille, the way a ball grille reads from above
    for k, s in enumerate((0.62, 0.86, 1.0)):
        ring = cylinder(f"mic_ring{k}", 0.0292 * s, 0.0016, metal, (0.096 + (k - 1) * 0.0001, 0, 0.029),
                        (0, math.radians(90), 0), verts=48, parent=root)
        ring.scale = (1, 1, 1)
    cylinder("mic_tail", r * 0.7, 0.012, metal, (-0.1, 0, r), lie, parent=root)
    # the cable: from the tail, curving off the top edge of the frame
    curve = bpy.data.curves.new("mic_cable", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth, curve.bevel_resolution = 0.0032, 4
    spline = curve.splines.new("BEZIER")
    pts = [(-0.108, 0, r), (-0.2, 0.02, 0.003), (-0.27, 0.13, 0.003), (-0.22, 0.31, 0.003)]
    spline.bezier_points.add(len(pts) - 1)
    for bp, p in zip(spline.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    cable = link(bpy.data.objects.new("mic_cable", curve), root)
    cable.data.materials.append(ink)
    return root


def script_pages():
    paper = material("paper", "#F7F5EF", 0.86)
    ink = material("paper_ink", INK, 0.7)
    blue_ink = material("paper_blue", BLUE, 0.7)
    root = bpy.data.objects.new("script", None)
    link(root)
    root.location = (-0.245, -0.135, 0.0031)
    root.rotation_euler.z = math.radians(7)
    rounded_slab("page2", 0.21, 0.297, 0.00025, 0.0, paper, (0.012, -0.008, 0), rot_z=math.radians(-3), parent=root)
    rounded_slab("page1", 0.21, 0.297, 0.00025, 0.0, paper, (0, 0, 0.0003), parent=root)
    z = 0.0006
    text("p_head", "SCRIPT  04  ·  CLINIC FRONT DESK", 0.0062, ink, (-0.09, 0.128, z), parent=root, kind="mono")
    text("p_meta", "LANGUAGE  LG / EN      TAKE 01      00:00:09:00", 0.0042, ink, (-0.09, 0.117, z),
         parent=root, kind="mono")
    lines = [
        ("AVATAR", "Oli otya? Nkuyambe ntya leero?"),
        ("", "How are you? How can I help today?"),
        ("VISITOR", "Clinic opens at what time?"),
        ("AVATAR", "We open at eight in the morning,"),
        ("", "Monday to Saturday."),
        ("AVATAR", "Shall I book you a visit?"),
    ]
    y = 0.098
    for i, (who, line) in enumerate(lines):
        if who:
            text(f"p_who{i}", who, 0.0044, blue_ink, (-0.09, y, z), parent=root, kind="mono")
        text(f"p_line{i}", line, 0.0056, ink, (-0.055, y, z), parent=root)
        y -= 0.0125 if who == "" or (i + 1 < len(lines) and lines[i + 1][0] == "") else 0.017
    # a pencil across the page
    wood = material("pencil_wood", "#D8B48A", 0.6)
    paint = material("pencil_paint", INK, 0.35)
    lead = material("pencil_lead", "#2A2C30", 0.4, metallic=0.4)
    p = bpy.data.objects.new("pencil", None)
    link(p, root)
    p.location, p.rotation_euler.z = (0.03, 0.02, 0.0034), math.radians(-38)
    lie = (0, math.radians(90), 0)
    cylinder("pencil_body", 0.0037, 0.155, paint, (0, 0, 0), lie, verts=6, parent=p)
    cylinder("pencil_cone", 0.0037, 0.017, wood, (0.0862, 0, 0), lie, verts=24, parent=p, radius2=0.0011)
    cylinder("pencil_tip", 0.0011, 0.004, lead, (0.0965, 0, 0), lie, verts=12, parent=p, radius2=0.0002)
    cylinder("pencil_end", 0.0038, 0.004, material("pencil_metal", "#A7ADB4", 0.3, metallic=1), (-0.0795, 0, 0),
             lie, verts=24, parent=p)
    return root


def consent_card():
    white = material("card", "#FFFFFF", 0.38)
    ink = material("card_ink", INK, 0.6)
    root = rounded_slab("card", 0.0856, 0.054, 0.0008, 0.0032, white, (-0.072, -0.07, 0.0031),
                        rot_z=math.radians(14))
    band = rounded_slab("card_band", 0.0856, 0.014, 0.00005, 0.0, material("card_blue", BLUE, 0.5),
                        (0, 0.02, 0.0008), parent=root)
    text("card_t1", "CONSENT RECORD", 0.0042, material("card_white", "#FFFFFF", 0.5), (-0.038, 0.0185, 0.00086),
         parent=root, kind="mono")
    text("card_t2", "Recorded on camera", 0.0039, ink, (-0.038, 0.004, 0.0009), parent=root)
    text("card_t3", "Revocable at any time", 0.0039, ink, (-0.038, -0.0035, 0.0009), parent=root)
    text("card_t4", "REF 7F-21-0419", 0.0032, ink, (-0.038, -0.019, 0.0009), parent=root, kind="mono")
    return root


def slate():
    acrylic = material("slate", "#F3F3F1", 0.22)
    ink = material("slate_ink", INK, 0.5)
    root = bpy.data.objects.new("slate", None)
    link(root)
    root.location = (0.252, -0.14, 0.0031)
    root.rotation_euler.z = math.radians(-6)
    w, h = 0.17, 0.125
    rounded_slab("slate_board", w, h, 0.004, 0.003, acrylic, (0, 0, 0), parent=root, soft=0.0006)
    z = 0.00405
    rows = (("PROD", "AVATAR PLATFORM"), ("SCENE", "04  CLINIC"), ("TAKE", "01"), ("LANG", "LG  SW  EN"))
    for i, (k, v) in enumerate(rows):
        y = 0.032 - i * 0.022
        rounded_slab(f"slate_rule{i}", w - 0.016, 0.0009, 0.00005, 0.0, ink, (0, y - 0.006, z), parent=root)
        text(f"slate_k{i}", k, 0.0045, ink, (-w / 2 + 0.009, y, z), parent=root, kind="mono")
        text(f"slate_v{i}", v, 0.0078, ink, (-w / 2 + 0.042, y, z), parent=root)
    # the clapper: a striped arm hinged at the left end of the top edge
    hinge = bpy.data.objects.new("slate_hinge", None)
    link(hinge, root)
    hinge.location = (-w / 2, h / 2 + 0.002, 0.004)
    arm_h = 0.022
    stripe_w = 0.017
    n = int(w / stripe_w)
    for i in range(n):
        colour = ink if i % 2 == 0 else acrylic
        rounded_slab(f"slate_arm{i}", stripe_w, arm_h, 0.005, 0.0, colour,
                     (stripe_w / 2 + i * stripe_w, arm_h / 2, 0), parent=hinge)
    rounded_slab("slate_base", w, arm_h * 0.55, 0.004, 0.0, ink, (w / 2, -arm_h * 0.25 + 0.002, -0.004 + 0.0001),
                 parent=hinge)
    return root, hinge


def tape_roll():
    tape = material("tape", TAPE, 0.8)
    core = material("tape_core", "#B49A74", 0.75)
    root = bpy.data.objects.new("tape_roll", None)
    link(root)
    root.location = (-0.038, 0.142, 0.0031)
    outer = cylinder("roll_outer", 0.052, 0.048, tape, (0, 0, 0.024), verts=64, parent=root)
    hole = cylinder("roll_hole", 0.036, 0.06, tape, (0, 0, 0.024), verts=64, parent=root)
    hole.hide_render = hole.hide_viewport = True
    boolean = outer.modifiers.new("hole", "BOOLEAN")
    boolean.object, boolean.operation = hole, "DIFFERENCE"
    ring = cylinder("roll_core", 0.0365, 0.048, core, (0, 0, 0.024), verts=64, parent=root)
    hole2 = cylinder("roll_core_hole", 0.033, 0.06, core, (0, 0, 0.024), verts=64, parent=root)
    hole2.hide_render = hole2.hide_viewport = True
    b2 = ring.modifiers.new("hole", "BOOLEAN")
    b2.object, b2.operation = hole2, "DIFFERENCE"
    return root


def tape_label(name, word, location, rot_deg, length=0.088):
    tape = material("tape", TAPE, 0.8)
    ink = material("tape_ink", INK, 0.6)
    strip = rounded_slab(name, length, 0.024, 0.0004, 0.0, tape, location, rot_z=math.radians(rot_deg))
    text(f"{name}_t", word, 0.0094, ink, (0, -0.0034, 0.00045), parent=strip, align="CENTER", spacing=1.06)
    return strip


# ---------------------------------------------------------------- light, camera, motion

def lights():
    scene = bpy.context.scene
    sun = link(bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")))
    sun.data.energy = 1.8
    sun.data.angle = math.radians(3.5)
    sun.data.color = (1.0, 0.955, 0.88)
    sun.rotation_euler = Euler((math.radians(38), 0, math.radians(-128)))  # from the top left of frame
    fill = link(bpy.data.objects.new("fill", bpy.data.lights.new("fill", "AREA")))
    fill.data.energy, fill.data.size, fill.data.color = 9, 1.6, (0.93, 0.96, 1.0)
    fill.location = (0.6, -0.9, 1.1)
    fill.rotation_euler = (Vector((0.05, 0, 0)) - fill.location).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("desk")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.86, 0.88, 0.92, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.14
    scene.world = world


def camera_pose(phase, height=DISTANCE, target=TARGET, tilt=TILT, extra_roll=0.0):
    loc = target + Vector((DRIFT_X * math.sin(phase), -height * math.sin(tilt) + DRIFT_Y * math.sin(2 * phase),
                           height * math.cos(tilt)))
    aim = target + Vector((DRIFT_X * 0.35 * math.sin(phase), 0, 0))
    rot = (aim - loc).to_track_quat("-Z", "Y").to_euler()
    rot.rotate_axis("Z", ROLL * math.sin(phase) + extra_roll)
    return loc, rot


def make_camera():
    scene = bpy.context.scene
    cam = link(bpy.data.objects.new("CAM_desk", bpy.data.cameras.new("CAM_desk")))
    scene.camera = cam
    cam.data.lens = LENS
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36.0
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 5.6
    return cam


def key_loop_camera(cam):
    for f in range(LOOP + 1):
        loc, rot = camera_pose(2 * math.pi * f / LOOP)
        cam.location, cam.rotation_euler = loc, rot
        cam.data.dof.focus_distance = (Vector((0.066, -0.012, 0.01)) - loc).length
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def push_pose(cam, i, n):
    """Push frame i of n, two eased halves meeting the loop pose exactly at i = n // 2."""
    half = n // 2
    phone_centre = Vector((0.066, -0.012, 0.012))
    if i < half:
        e = smooth(i / half)
        height = 1.55 + (DISTANCE - 1.55) * e
        tilt = math.radians(30) + (TILT - math.radians(30)) * e
        loc, rot = camera_pose(0.0, height=height, tilt=tilt, extra_roll=math.radians(-6) * (1 - e))
        focus = phone_centre
    else:
        e = smooth((i - half) / (n - 1 - half))
        target = TARGET.lerp(phone_centre, e)
        height = DISTANCE + (0.40 - DISTANCE) * e  # the whole screen fills the frame height
        tilt = TILT * (1 - e)
        # end square to the phone, so its screen fills the frame upright for the UI handover
        loc, rot = camera_pose(0.0, height=height, target=target, tilt=tilt, extra_roll=math.radians(-11) * e)
        focus = phone_centre
    cam.location, cam.rotation_euler = loc, rot
    cam.data.dof.focus_distance = (focus - loc).length
    cam.data.dof.aperture_fstop = 5.6 + 6.0 * (e if i >= half else 0)


def animate(bars, words, sub, hinge):
    # waveform: whole-cycle harmonics, under an envelope that is zero outside SPEAK
    a, b = SPEAK
    for i, bar in enumerate(bars):
        for f in range(LOOP + 1):
            env = smooth((f - a) / 8) * smooth((b - f) / 8)
            p = 2 * math.pi * f / LOOP
            v = abs(math.sin(p * 23 + i * 0.9) * 0.6 + math.sin(p * 41 + i * 1.7) * 0.4)
            centre = 1 - abs(i - (len(bars) - 1) / 2) / ((len(bars) - 1) / 2) * 0.55
            bar.scale.y = 0.003 + env * centre * (0.006 + 0.038 * v)
            bar.keyframe_insert("scale", index=1, frame=f)
    # captions: each word appears on its beat, all clear at CLEAR
    span = (b - a) / len(words)
    for i, word in enumerate(words + [sub]):
        on = a + int(i * span) if word is not sub else b - 10
        for f, vis in ((0, 0.0), (on - 1, 0.0), (on + 3, 1.0), (CLEAR[0], 1.0), (CLEAR[1], 0.0), (LOOP, 0.0)):
            word.scale = (vis, vis, vis) if vis else (0.0001, 0.0001, 0.0001)
            word.keyframe_insert("scale", frame=f)
    # slate: open 24 degrees, clap shut fast, hold, reopen slowly
    open_ = math.radians(24)
    o, shut, hold, back = CLAP
    for f, ang in ((0, open_), (o, open_), (shut, 0.0), (hold, 0.0), (back, open_), (LOOP, open_)):
        hinge.rotation_euler.y = -ang
        hinge.keyframe_insert("rotation_euler", index=1, frame=f)
    for obj in [*bars, *words, sub, hinge]:
        ad = obj.animation_data
        if ad and ad.action:
            for fc in _fcurves(ad):
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER" if obj is hinge else "LINEAR"
                    if obj is hinge and kp.co.x == shut:
                        kp.interpolation = "CONSTANT"


def _fcurves(ad):
    """F-curves of an animation in Blender 5 (layered actions) or older."""
    action = ad.action
    if hasattr(action, "fcurves") and len(getattr(action, "fcurves", [])):
        return list(action.fcurves)
    out = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--frames", type=int, default=0, help="render only the first N frames (0: all)")
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument("--size", default="1600x900")
    parser.add_argument("--still", action="store_true", help="poster only")
    parser.add_argument("--at", type=int, default=0, help="loop frame (or push frame with --push) for the poster")
    parser.add_argument("--push", type=int, default=0, help="render the push-through in N frames instead of the loop")
    args = parser.parse_args(argv)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk_and_mat()
    _, bars, words, sub = phone(CAPTION_WORDS)
    microphone()
    script_pages()
    consent_card()
    _, hinge = slate()
    tape_roll()
    tape_label("tape_lg", "LUGANDA", (-0.215, 0.118, 0.0031), 4)
    tape_label("tape_sw", "SWAHILI", (0.142, 0.178, 0.0031), -9)
    tape_label("tape_en", "ENGLISH", (-0.09, -0.188, 0.0034), -2)
    lights()
    cam = make_camera()
    animate(bars, words, sub, hinge)

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, LOOP - 1  # frame LOOP equals frame 0: rendered once
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = args.samples
    if hasattr(scene.eevee, "use_raytracing"):
        scene.eevee.use_raytracing = True
    if hasattr(scene.eevee, "use_shadows"):
        scene.eevee.use_shadows = True
    scene.view_settings.view_transform = "Standard"  # brand colours render as themselves
    scene.view_settings.look = "None"
    scene.render.film_transparent = False
    scene.render.resolution_x, scene.render.resolution_y = (int(v) for v in args.size.split("x"))
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"

    report = {"scene": "studio-desk", "size": args.size, "samples": args.samples, "fps": FPS}

    def place(i):
        if args.push:
            half = args.push // 2
            scene.frame_set((LOOP - half + i) % LOOP if i < half else (i - half) % LOOP)
            push_pose(cam, i, args.push)
        else:
            scene.frame_set(i)

    if not args.push:
        key_loop_camera(cam)
    t = time.time()
    place(args.at)
    scene.render.filepath = str(out / "poster.png")
    bpy.ops.render.render(write_still=True)
    report["poster_s"] = round(time.time() - t, 1)

    if not args.still:
        (out / "frames").mkdir(exist_ok=True)
        total = args.push or LOOP
        count = min(total, args.frames or total)
        t = time.time()
        for i in range(count):
            place(i)
            scene.render.filepath = str(out / "frames" / f"{i + 1:04d}.png")
            bpy.ops.render.render(write_still=True)
        report.update(mode="push" if args.push else "loop", frames=count, frames_s=round(time.time() - t, 1))
        if args.push:
            report["meets_loop_at"] = args.push // 2 + 1
    report["total_s"] = round(time.time() - started, 1)
    (out / "hero.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("DESK", json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
