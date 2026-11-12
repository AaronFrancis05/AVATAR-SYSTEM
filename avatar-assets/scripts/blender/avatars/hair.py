"""Scripted hairstyles for styles the CC0 MPFB packs do not have (prompt A4).

    hair.build("braided updo", body, rig, textures_folder) -> Hair object

Each style is one mesh named Hair with one Principled material named Hair, skinned to the head
bone. Geometry starts from MPFB's `scalp` vertex group, so it fits any MPFB head. Textures are
generated here from fixed seeds, so a rebuild writes identical files and no outside asset is used.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SEED = 7
HAIR_BLACK = np.array([0.06, 0.048, 0.042], dtype=np.float32)  # sRGB
SCALP = np.array([0.11, 0.075, 0.06], dtype=np.float32)  # scalp and roots between cornrows
FRONT = Vector((0, -1, 0))

# Braided updo: raised cornrows from the hairline up to a coiled bun on the crown.
ROWS = 30
ROW_SEGMENTS = 12
ROW_WIDTH = 0.011
ROW_HEIGHT = 0.0045
ROW_LIFT = 0.003  # a cornrow's base sits this far off the skin, clear of the scalp cap...
ROW_TIP_LIFT = 0.0006  # ...and this far where it runs past the cap's edge to the hairline
BRAID_TILE_M = 0.03  # one texture tile along a braid holds 3 stitches of 1 cm
BUN_AXIS = Vector((0, 0.5, 1)).normalized()  # crown, tilted back
BUN_RADII = (0.068, 0.068, 0.062)  # half-width, half-depth, height of the bun dome
BUN_SINK = 0.02  # how far the dome's base sits below the top of the head
BUN_TURNS = 9  # coils of braid wrapped around the dome; they overlap, so no gaps show
BUN_COIL_SEGMENTS = 22  # per turn
HAIRLINE_SMOOTH = 3  # bins each side averaged into the hairline, so the cap's edge has no steps
CAP_LIFT = 0.002  # the scalp cap sits this far off the skin...
CAP_EDGE_LIFT = 0.0004  # ...tapering to this at its edge, so no shelf shows at the nape
CAP_INSET = 0.1  # rad: the cap stops about one braid segment above the hairline, so the braids'
                 # tapered tips lie on skin past its edge instead of over a band of bare cap

# Long wavy: centre part; strands hug the head down to the ears, then fall in waves past the
# shoulders. Two layers: a wide inner layer for volume, a narrower lifted layer for detail.
CARD_LAYERS = ((110, 0.05, 0.0, 0.010), (80, 0.035, 0.006, 0.016))  # count, width, lift, wave
CARD_SEGMENTS = 14
CARD_LENGTH = (0.36, 0.48)
RELEASE_DROP = 0.07  # strands leave the scalp this far below the head centre, near the ears
FACE_CLEAR_X = 0.075


def build(style, body, rig, folder):
    builders = {"braided updo": build_updo, "long wavy": build_wavy}
    if style not in builders:
        raise ValueError(f"no scripted hair for {style!r}; known: {sorted(builders)}")
    return builders[style](body, rig, folder)


# ---------------------------------------------------------------- textures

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


def height_to_normal(height, strength):
    grad_y, grad_x = np.gradient(height)
    normal = np.dstack((-grad_x * strength, -grad_y * strength, np.ones_like(height)))
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return np.dstack((normal * 0.5 + 0.5, np.ones_like(height)))


def braid_tile(size=512):
    """One braid across u (scalp at the edges), three chevron stitches along v. Tiles both ways."""
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    across = (u - 0.5) / 0.42  # braid fills 84% of the tile; the rest is scalp
    ridge = np.sqrt(np.clip(1 - across ** 2, 0, 1))
    phase = v * 3 + np.abs(across) * 0.9  # chevrons: two strands crossing at the centre seam
    lump = np.sin(np.pi * (phase % 1.0)) ** 0.5
    seam = np.exp(-(across / 0.12) ** 2) * 0.35
    fibre = 0.85 + 0.15 * np.sin(2 * np.pi * 14 * phase)
    height = ridge * (0.35 + 0.65 * lump) - seam * ridge
    shade = np.clip(0.45 + 1.0 * height * fibre, 0, 1.6)[..., None]
    on_braid = (ridge > 0)[..., None]
    rgb = np.where(on_braid, HAIR_BLACK * shade, SCALP)
    base = np.dstack((rgb, np.ones((size, size))))
    return base, height_to_normal(height, size * 0.02)


def strand_atlas(size=1024):
    """Left half: dense opaque strands for the scalp cap. Right half: one card with alpha strands."""
    rng = np.random.default_rng(SEED)
    half = size // 2
    rows = (np.arange(size) + 0.5) / size
    cols = np.arange(half) + 0.5
    out = np.zeros((size, size, 4), dtype=np.float32)
    for side, count, opaque in ((0, 220, True), (1, 70, False)):
        cover = np.zeros((size, half), dtype=np.float32)
        shade = np.zeros((size, half), dtype=np.float32)
        for _ in range(count):
            centre = rng.uniform(0.04, 0.96) * half
            amp = rng.uniform(0.03, 0.06) * half if opaque else rng.uniform(0.05, 0.11) * half
            freq, phase = rng.uniform(1.6, 3.2), rng.uniform(0, 2 * math.pi)
            width = rng.uniform(0.010, 0.022) * half
            wave = 2 * math.pi * (freq * rows + phase)
            taper = np.ones_like(rows) if opaque else 1 - 0.6 * rows ** 3
            dist = np.abs(cols[None, :] - (centre + amp * np.sin(wave))[:, None]) / (width * taper[:, None])
            strand = np.clip(1 - dist, 0, 1) ** 1.2
            if not opaque:
                end = rng.uniform(0.72, 1.0)  # strands end at different lengths, so tips are ragged
                strand *= (np.clip((end - rows) / 0.12, 0, 1) * np.clip(rows / 0.12, 0, 1))[:, None]
            tone = rng.uniform(0.7, 1.3) * (0.6 + 0.6 * (0.5 + 0.5 * np.cos(wave)))  # sheen on crests
            shade = shade * (1 - strand) + strand * tone[:, None]
            cover = 1 - (1 - cover) * (1 - strand)
        rgb = HAIR_BLACK * np.clip(shade, 0.35, 1.2 if opaque else 1.5)[..., None] * (0.8 if opaque else 1.0)
        edge = np.clip(np.minimum(cols, half - cols) / (0.07 * half), 0, 1)[None, :]  # no straight edges
        alpha = np.ones_like(cover) if opaque else cover * edge
        out[:, side * half:(side + 1) * half] = np.dstack((rgb, alpha))
    # Under the clip the colour stays dark, so no light fringe shows at strand edges.
    return out


def hair_material(base, normal=None, clip=None, double_sided=False, roughness=0.55, specular=0.5):
    material = bpy.data.materials.new("Hair")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    image = tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(base), check_existing=True)
    tree.links.new(image.outputs["Color"], bsdf.inputs["Base Color"])
    if normal is not None:
        normal_image = tree.nodes.new("ShaderNodeTexImage")
        normal_image.image = bpy.data.images.load(str(normal), check_existing=True)
        normal_image.image.colorspace_settings.name = "Non-Color"
        normal_map = tree.nodes.new("ShaderNodeNormalMap")
        tree.links.new(normal_image.outputs["Color"], normal_map.inputs["Color"])
        tree.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    if clip is not None:
        threshold = tree.nodes.new("ShaderNodeMath")
        threshold.operation = "GREATER_THAN"
        threshold.inputs[1].default_value = clip
        tree.links.new(image.outputs["Alpha"], threshold.inputs[0])
        tree.links.new(threshold.outputs[0], bsdf.inputs["Alpha"])
        material.surface_render_method = "DITHERED"
    material.use_backface_culling = not double_sided
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = specular
    return material


# ---------------------------------------------------------------- geometry

def head_frame(body):
    """Centre and radius of the cranium, from the vertices the head bone owns."""
    graph = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    bm.from_object(body, graph)
    deform = bm.verts.layers.deform.active
    index = body.vertex_groups["head"].index
    points = np.array([v.co[:] for v in bm.verts if v[deform].get(index, 0) > 0.5])
    bm.free()
    low, high = points.min(0), points.max(0)
    radius = float(((high[0] - low[0]) + (high[1] - low[1])) / 4)
    return Vector((0.0, float(low[1] + high[1]) / 2, float(high[2]) - radius)), radius


def scalp_shell(body, offset):
    """The scalp faces of the body, pushed out along their normals. Ears are left out."""
    graph = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    bm.from_object(body, graph)
    deform = bm.verts.layers.deform.active
    if deform is None:
        raise RuntimeError("Body has no vertex weights; cannot find the scalp")
    scalp, ears = body.vertex_groups["scalp"].index, body.vertex_groups["ears"].index

    def keep(vert):
        weights = vert[deform]
        return weights.get(scalp, 0) > 0.5 and weights.get(ears, 0) < 0.5

    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not all(keep(v) for v in f.verts)], context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.verts.layers.deform.remove(deform)  # body group indices mean nothing on the hair
    for layer in list(bm.loops.layers.uv.values()):
        bm.loops.layers.uv.remove(layer)  # the body's UVs; hair sets its own as the only map
    bm.normal_update()
    for vert in bm.verts:
        vert.co += vert.normal * offset
    for face in bm.faces:
        face.smooth = True
    return bm


def head_surface(body):
    """BVH of the body's skin (helper geometry left out), to put the cap's edge on the skin."""
    graph = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    bm.from_object(body, graph)
    deform = bm.verts.layers.deform.active
    skin = body.vertex_groups["body"].index
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not all(v[deform].get(skin, 0) > 0.5 for v in f.verts)],
                     context="FACES")
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


def direction_at(axis, azimuth, polar):
    e1, e2 = frame(axis)
    return axis * math.cos(polar) + (e1 * math.cos(azimuth) + e2 * math.sin(azimuth)) * math.sin(polar)


def frame(axis):
    """Two unit vectors across `axis`, the first pointing as far forward as it can."""
    e1 = (FRONT - axis * FRONT.dot(axis)).normalized()
    return e1, axis.cross(e1)


def angles_about(point, centre, axis):
    """(azimuth, polar) of a point about an axis through centre."""
    e1, e2 = frame(axis)
    d = (point - centre).normalized()
    return math.atan2(d.dot(e2), d.dot(e1)), math.acos(max(-1.0, min(1.0, d.dot(axis))))


def spherical_uv(bm, uv, faces, centre, axis, to_uv):
    """Set loop UVs from (azimuth, polar angle) about axis, mending the azimuth seam per face."""
    e1, e2 = frame(axis)
    for face in faces:
        angles = []
        for loop in face.loops:
            d = (loop.vert.co - centre).normalized()
            angles.append((math.atan2(d.dot(e2), d.dot(e1)), math.acos(max(-1.0, min(1.0, d.dot(axis))))))
        if max(a for a, _ in angles) - min(a for a, _ in angles) > math.pi:
            angles = [(a + 2 * math.pi if a < 0 else a, p) for a, p in angles]
        for loop, (azimuth, polar) in zip(face.loops, angles):
            loop[uv].uv = to_uv(azimuth, polar)


def finish(bm, rig, collection, material):
    mesh = bpy.data.meshes.new("Hair")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    obj = bpy.data.objects.new("Hair", mesh)
    collection.objects.link(obj)
    group = obj.vertex_groups.new(name="head")
    group.add(range(len(mesh.vertices)), 1.0, "REPLACE")
    obj.parent = rig
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    return obj


def ridge(bm, uv, points, normals, width, height, taper=0.08):
    """A raised braid along `points`: five verts per section, four quads per segment."""
    across_u = (0.08, 0.29, 0.5, 0.71, 0.92)  # the braid part of the tile, edge to edge
    profile = ((-0.5, 0.0), (-0.25, 0.8), (0.0, 1.0), (0.25, 0.8), (0.5, 0.0))
    count = len(points)
    sections, length = [], 0.0
    for i, (point, normal) in enumerate(zip(points, normals)):
        tangent = (points[min(i + 1, count - 1)] - points[max(i - 1, 0)]).normalized()
        side = tangent.cross(normal).normalized()
        if i:
            length += (points[i] - points[i - 1]).length
        fade = min(1.0, i / (taper * count), (count - 1 - i) / (taper * count)) if taper else 1.0
        fade = max(fade, 0.4)
        verts = [bm.verts.new(point + side * (width * fade * s) + normal * (height * fade * h))
                 for s, h in profile]
        sections.append((verts, length / BRAID_TILE_M))
    for (a, va), (b, vb) in zip(sections, sections[1:]):
        for k in range(4):
            face = bm.faces.new((a[k], a[k + 1], b[k + 1], b[k]))
            face.smooth = True
            coords = ((across_u[k], va), (across_u[k + 1], va), (across_u[k + 1], vb), (across_u[k], vb))
            for loop, coord in zip(face.loops, coords):
                loop[uv].uv = coord
    # Close both ends, facing out along the braid, so no open end shows at the hairline.
    for (verts, v), outward in ((sections[0], points[0] - points[1]), (sections[-1], points[-1] - points[-2])):
        face = bm.faces.new(verts)
        face.normal_update()
        if face.normal.dot(outward) < 0:
            face.normal_flip()
        for loop, u in zip(face.loops, across_u):
            loop[uv].uv = (u, v)


def hairline(bm, centre, axis, bins=72):
    """Polar angle of the scalp's edge, per azimuth bin and smoothed, so rows start where hair
    starts and the cap's edge is a clean curve rather than the body mesh's quad steps."""
    polar = np.zeros(bins)
    for vert in bm.verts:
        azimuth, p = angles_about(vert.co, centre, axis)
        polar[int((azimuth % (2 * math.pi)) / (2 * math.pi) * bins) % bins] = max(
            polar[int((azimuth % (2 * math.pi)) / (2 * math.pi) * bins) % bins], p)
    for i in np.flatnonzero(polar == 0):  # an empty bin borrows from its neighbours
        polar[i] = max(polar[(i - 1) % bins], polar[(i + 1) % bins])
    window = np.arange(-HAIRLINE_SMOOTH, HAIRLINE_SMOOTH + 1)
    polar = np.array([polar[(i + window) % bins].mean() for i in range(bins)])  # circular average

    def at(azimuth):
        x = (azimuth % (2 * math.pi)) / (2 * math.pi) * bins
        i, t = int(x) % bins, x - int(x)
        return polar[i] * (1 - t) + polar[(i + 1) % bins] * t

    return at


def build_updo(body, rig, folder):
    centre, radius = head_frame(body)
    bm = scalp_shell(body, 0.0)
    scalp = BVHTree.FromBMesh(bm)  # rows and the bun sit on the real scalp, never on an ear
    edge = hairline(bm, centre, BUN_AXIS)
    uv = bm.loops.layers.uv.new("UVMap")
    skin = head_surface(body)
    rim = {v for e in bm.edges if e.is_boundary for v in e.verts}
    for vert in rim:  # the cap's edge onto a smooth curve just inside the hairline, on the skin
        azimuth, _ = angles_about(vert.co, centre, BUN_AXIS)
        location = skin.ray_cast(centre, direction_at(BUN_AXIS, azimuth, edge(azimuth) - CAP_INSET))[0]
        if location is not None and (location - vert.co).length < 0.03:
            vert.co = location
    bm.normal_update()
    next_ring = {n for v in rim for e in v.link_edges for n in e.verts} - rim
    for vert in bm.verts:
        lift = CAP_EDGE_LIFT if vert in rim else (CAP_LIFT + CAP_EDGE_LIFT) / 2 if vert in next_ring else CAP_LIFT
        vert.co += vert.normal * lift
    for face in bm.faces:
        for loop in face.loops:
            loop[uv].uv = (0.03, 0.5)  # the scalp strip of the tile shows between rows

    # Bun: a flattened dome sunk into the crown, with a braid coiled around it.
    hit = scalp.ray_cast(centre, BUN_AXIS)
    top = hit[0] if hit[0] is not None else centre + BUN_AXIS * radius
    dome_centre = top - BUN_AXIS * BUN_SINK
    rotation = BUN_AXIS.to_track_quat("Z", "Y").to_matrix()
    place = Matrix.Translation(dome_centre) @ rotation.to_4x4() @ Matrix.Diagonal((*BUN_RADII, 1))
    local = place.inverted()
    made = bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0, matrix=place)
    bmesh.ops.delete(bm, geom=[v for v in made["verts"] if (local @ v.co).z < -0.25], context="VERTS")
    dome_faces = {f for v in made["verts"] if v.is_valid for f in v.link_faces}
    for face in dome_faces:
        face.smooth = True
        coords = [local @ loop.vert.co for loop in face.loops]
        lon = [math.atan2(c.y, c.x) for c in coords]
        if max(lon) - min(lon) > math.pi:
            lon = [a + 2 * math.pi if a < 0 else a for a in lon]
        for loop, c, a in zip(face.loops, coords, lon):
            lat = math.acos(max(-1.0, min(1.0, c.z)))
            loop[uv].uv = (lat / (math.pi / 2) * BUN_TURNS, a / (2 * math.pi) * 12)
    rx, ry, rz = BUN_RADII
    points, normals = [], []
    for i in range(BUN_TURNS * BUN_COIL_SEGMENTS + 1):
        t = i / (BUN_TURNS * BUN_COIL_SEGMENTS)
        polar = (math.pi / 2) * (1 - t) * 0.96 + 0.04
        azimuth = 2 * math.pi * BUN_TURNS * t
        unit = Vector((math.sin(polar) * math.cos(azimuth), math.sin(polar) * math.sin(azimuth), math.cos(polar)))
        normal = rotation @ Vector((unit.x / rx ** 2, unit.y / ry ** 2, unit.z / rz ** 2)).normalized()
        points.append(place @ unit + normal * 0.002)
        normals.append(normal)
    ridge(bm, uv, points, normals, 0.013, 0.003, taper=0.03)

    # Cornrows: each runs from the hairline up to the dome's base, following the scalp.
    base_polar = math.atan2(rx, (dome_centre - centre).dot(BUN_AXIS))
    e1, e2 = frame(BUN_AXIS)
    for row in range(ROWS):
        azimuth = 2 * math.pi * (row + 0.5) / ROWS
        start, end = edge(azimuth), base_polar + 0.04  # braid ends cover the cap's edge
        if start <= end + 0.1:
            continue
        points, normals = [], []
        for i in range(ROW_SEGMENTS + 1):
            polar = start + (end - start) * i / ROW_SEGMENTS
            direction = direction_at(BUN_AXIS, azimuth, polar)
            location, normal, _, _ = scalp.ray_cast(centre, direction)  # stays on this azimuth
            if location is None:
                location, normal, _, _ = scalp.find_nearest(centre + direction * radius)
            if location is None:
                break
            # On the cap the braid clears it; past the cap's edge its tip rests on the skin.
            onto_skin = max(0.0, min(1.0, (polar - (edge(azimuth) - CAP_INSET - 0.05)) / 0.05))
            points.append(location + normal * (ROW_LIFT * (1 - onto_skin) + ROW_TIP_LIFT * onto_skin))
            normals.append(normal)
        if len(points) > 2:
            ridge(bm, uv, points, normals, ROW_WIDTH, ROW_HEIGHT)

    base, normal = braid_tile()
    material = hair_material(save_png(base, folder / "hair_updo_base_color.png"),
                             save_png(normal, folder / "hair_updo_normal.png"))
    return finish(bm, rig, body.users_collection[0], material)


def grow_card(root, side, length, lift, scalp, body, centre, release_z):
    """A strand path: combed over the scalp away from the part, released near the ears, then
    falling with a gentle outward drift. Returns (points, normals) with normals facing out."""
    step = length / CARD_SEGMENTS
    points, normals = [root.copy()], []
    point = root.copy()
    for k in range(CARD_SEGMENTS):
        if point.z > release_z:
            ahead = point + Vector((side * 0.45, 0.0, -1.0)).normalized() * step
            location, normal, _, _ = scalp.find_nearest(ahead)
            if location is None:
                location, normal = ahead, Vector((side, 0, 0))
            volume = 0.003 + 0.008 * min(1.0, (k + 1) * step / 0.09)  # hair thickens away from the root
            point = location + normal * (volume + lift)
        else:
            point = point + Vector((side * 0.12, 0.04, -1.0)).normalized() * step
            location, normal, _, _ = body.find_nearest(point)
            margin = 0.012 + lift
            if location is not None and (point - location).dot(normal) < margin:
                point = location + normal * margin
            normal = Vector((point.x - centre.x, point.y - centre.y, 0))
            normal = normal.normalized() if normal.length > 1e-6 else Vector((side, 0, 0))
        if point.y < centre.y - 0.03 and abs(point.x) < FACE_CLEAR_X and point.z > centre.z - 0.16:
            point.x = math.copysign(FACE_CLEAR_X, side)  # never across the eyes or mouth
        points.append(point.copy())
        normals.append(normal)
    normals.insert(0, normals[0])
    return points, normals


def build_wavy(body, rig, folder):
    rng = np.random.default_rng(SEED)
    centre, radius = head_frame(body)
    bm = scalp_shell(body, 0.0)
    scalp = BVHTree.FromBMesh(bm)
    uv = bm.loops.layers.uv.new("UVMap")
    for vert in bm.verts:
        vert.co += vert.normal * 0.003
    up = Vector((0, 0.1, 1)).normalized()
    spherical_uv(bm, uv, list(bm.faces), centre, up,
                 lambda a, p: (0.02 + 0.46 * ((a + math.pi) % (2 * math.pi)) / (2 * math.pi), p / math.pi))

    faces = list(bm.faces)
    areas = np.array([f.calc_area() for f in faces])
    graph = bpy.context.evaluated_depsgraph_get()
    body_tree = BVHTree.FromObject(body, graph)
    for count, width, lift, wave in CARD_LAYERS:
        for number, index in enumerate(rng.choice(len(faces), count, p=areas / areas.sum())):
            face = faces[index]
            corner = face.verts[int(rng.integers(len(face.verts)))].co
            root = face.calc_center_median().lerp(corner, float(rng.uniform(0, 0.8)))
            side = 1.0 if root.x > 0.006 else -1.0 if root.x < -0.006 else (1.0 if number % 2 else -1.0)
            release_z = centre.z - RELEASE_DROP + float(rng.uniform(-0.03, 0.02))  # no straight edge
            path, normals = grow_card(root, side, float(rng.uniform(*CARD_LENGTH)), lift,
                                      scalp, body_tree, centre, release_z)
            phase = float(rng.uniform(0, 2 * math.pi))
            twist = float(rng.uniform(-0.35, 0.35))
            pairs = []
            for i, (point, normal) in enumerate(zip(path, normals)):
                s = i / CARD_SEGMENTS
                tangent = (path[min(i + 1, CARD_SEGMENTS)] - path[max(i - 1, 0)]).normalized()
                across = tangent.cross(normal).normalized()
                across.rotate(Matrix.Rotation(twist * s, 3, tangent))
                free = max(0.0, min(1.0, (release_z - point.z) / 0.05))  # 0 on the scalp
                swing = free * wave * math.sin(2 * math.pi * 2.2 * s + phase)
                middle = point + normal * swing + across * (0.5 * swing)
                half = width * (0.45 + 0.55 * min(1.0, s / 0.3)) * (1 - 0.35 * s) / 2  # narrow at the root
                pairs.append((bm.verts.new(middle - across * half), bm.verts.new(middle + across * half), s))
            for (a0, b0, s0), (a1, b1, s1) in zip(pairs, pairs[1:]):
                face = bm.faces.new((a0, b0, b1, a1))
                face.smooth = True
                for loop, coord in zip(face.loops, ((0.5, s0), (1.0, s0), (1.0, s1), (0.5, s1))):
                    loop[uv].uv = coord

    base = save_png(strand_atlas(), folder / "hair_wavy_base_color.png")
    material = hair_material(base, clip=0.3, double_sided=True, roughness=0.7, specular=0.25)
    return finish(bm, rig, body.users_collection[0], material)
