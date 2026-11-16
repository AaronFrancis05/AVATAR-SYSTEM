"""A8: pose correctives from specs/correctives.yaml, built by script and driven by joint angles.

Linear skinning thins and pinches the skin at a deep elbow bend and at the shoulder when the
arm lifts or swings forward. For each entry and side this poses one bone about one local axis,
lets Blender's Corrective Smooth relax the skin near the joint, maps that posed shape back to
rest space through each vertex's inverse skinning matrix, and stores the difference as a shape
key. An entry with `relax` then slides the skin along that shape so a crease's squeeze is shared
over the region (_relax_strain). Keys are built in spec order with the earlier ones live, so a
later key holds only what the earlier ones leave uncorrected. A driver turns the key on with the
same swing reading the spec gives the web player.

    build(spec)  # from build_avatar.py --only correctives
"""
import bpy
import numpy as np
from mathutils import Euler, Quaternion, Vector
from mathutils.bvhtree import BVHTree

import conventions as cv
import rig_poses

PREFIX = cv.CORRECTIVE_PREFIX
REGION_GROUP = "_corrective_region"
RELAX_STEP = 0.5       # share of the way each vertex moves to its spring goal per pass
RELAX_REACH_M = 0.02   # how far a moved vertex may be from the surface it is put back on
RELAX_AREA_FLOOR = 0.4 # a move may not shrink a face that is under this share of its rest area
RELAX_MARGIN_M = 0.03  # only the surface this close to the region is searched (well over the reach)


def recipe():
    """specs/correctives.yaml, shared by every avatar."""
    return cv.read_yaml(cv.repo_root() / "specs" / "correctives.yaml")


def key_name(name, side):
    return f"{PREFIX}{name}_{side}"


def player_rules():
    """The runtime rules of specs/correctives.yaml as plain data, for the web player's rig.json:
    one entry per corrective key and per twist bone, with the names and numbers it needs."""
    data = recipe()
    keys = []
    for name, entry in _entries(data):
        for side in ("l", "r"):
            keys.append({
                "key": key_name(name, side), "bone": f"{entry['bone']}_{side}",
                # swing of the bone's rotation from rest (swing then twist about Y), in radians:
                # 2 * asin of the swing quaternion's X or Z part, or the whole angle for a curl
                "reading": {"X": "swing_x", "Z": "swing_z", "curl": "swing_angle"}[entry["axis"]],
                "sign": _sign(entry, side), "start": entry["start"], "full": entry["angle"],
            })
    twists = [{"bone": f"{bone}_twist_01_{side}", "source": f"{entry['source']}_{side}", "axis": "Y",
               "share": entry["share"]}
              for bone, entry in data.get("twist_bones", {}).items() for side in ("l", "r")]
    return {"meshes": data["meshes"], "correctives": keys, "twist_bones": twists,
            "corrective_weight": "clamp((sign * reading - start) / (full - start), 0, 1)",
            "twist_rotation": "share of the source bone's twist about its Y axis, about the twist bone's Y axis"}


def _update():
    bpy.context.view_layer.update()


def _evaluated(obj):
    graph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(graph)
    mesh = ev.to_mesh()
    co = np.array([v.co for v in mesh.vertices])
    ev.to_mesh_clear()
    return co


def _skin_weights(obj, deform):
    """Vertex x bone weight matrix over the rig's deform bones, rows summing to 1."""
    column = {g.index: deform.index(g.name) for g in obj.vertex_groups if g.name in deform}
    weights = np.zeros((len(obj.data.vertices), len(deform)))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group in column:
                weights[v.index, column[g.group]] = g.weight
    return weights / np.maximum(weights.sum(axis=1, keepdims=True), 1e-9)


def _skin_matrices(rig, deform, weights):
    bones = np.array([np.array(rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted())
                      for n in deform])
    matrices = np.einsum("vb,bij->vij", weights, bones)
    matrices[weights.sum(axis=1) == 0] = np.eye(4)  # unweighted vertices do not move
    return matrices


def _entries(data):
    """The spec's correctives, with an entry that lists `bones` (bone: angle) opened into one per bone."""
    for name, entry in data["correctives"].items():
        if "bones" not in entry:
            yield name, entry
            continue
        for bone, angle in entry["bones"].items():
            yield f"{name}_{bone}", {**entry, "bone": bone, "joint": bone, "angle": float(angle)}


def _sign(entry, side):
    return -1.0 if side == "r" and entry["axis"] == "Z" else 1.0


def _curl_axis(rig, name, side):
    """Armature-space hinge that curls a finger bone toward the palm, as rig_poses.shape_hand turns it."""
    normal = rig_poses.palm_normal(rig, side)
    return rig_poses.direction(rig, f"{name.split('_')[0]}_01_{side}").cross(normal).normalized()


def _sculpt_pose(rig, entry, side):
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    if entry["axis"] == "curl":
        rig_poses.rotate(rig, f"{entry['bone']}_{side}",
                         Quaternion(_curl_axis(rig, entry["bone"], side), entry["angle"]))
        return
    bone = rig.pose.bones[f"{entry['bone']}_{side}"]
    angles = {"X": (1, 0, 0), "Z": (0, 0, 1)}[entry["axis"]]
    amount = entry["angle"] * _sign(entry, side)
    bone.matrix_basis = Euler([a * amount for a in angles], "XYZ").to_matrix().to_4x4()
    _update()


def _region(rig, entry, side, rest, weights, deform):
    centre = np.array(rig.data.bones[f"{entry['joint']}_{side}"].head_local)
    inner, outer = entry["radius"]
    t = np.clip((outer - np.linalg.norm(rest - centre, axis=1)) / (outer - inner), 0.0, 1.0)
    if entry["axis"] == "curl":  # one finger only: skin that another finger's bones also move stays out
        finger = entry["bone"].split("_")[0]
        others = [i for i, b in enumerate(deform) if b.split("_")[0] in rig_poses.FINGERS + ("thumb",)
                  and b.split("_")[0] != finger]
        t[weights[:, others].sum(axis=1) > 0.02] = 0.0
    return t * t * (3 - 2 * t)  # smoothstep falloff


def _smoothed(obj, region, iterations):
    """Posed shape of `obj` with Corrective Smooth over `region`, bound at the current rest."""
    group = obj.vertex_groups.get(REGION_GROUP) or obj.vertex_groups.new(name=REGION_GROUP)
    group.remove(list(range(len(obj.data.vertices))))
    for i in np.flatnonzero(region > 0):
        group.add([int(i)], float(region[i]), "REPLACE")
    smooth = obj.modifiers.new("_corrective_smooth", "CORRECTIVE_SMOOTH")
    smooth.vertex_group, smooth.rest_source, smooth.smooth_type = group.name, "BIND", "LENGTH_WEIGHTED"
    smooth.factor, smooth.iterations, smooth.use_pin_boundary = 0.5, iterations, False
    return smooth


def _face_turns(rig, deform, weights, mesh):
    """Rotation of each face's strongest bone (by its first vertex), as rig_check.py judges folds."""
    bones = np.array([np.array(rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted())
                      for n in deform])
    first = [p.vertices[0] for p in mesh.polygons]
    return bones[weights[first].argmax(axis=1), :3, :3]


def _relax_strain(posed, rest, mesh, region, passes, turns):
    """Slide the region's vertices along the posed surface until joined edges share their stretch.

    Linear skinning piles the shortening on the few edges in a crease. Each edge and quad
    diagonal is a spring at its rest length with stiffness 1 / rest length, so a chain of them
    settles at one common length ratio. After every pass a vertex goes back onto the posed
    surface, on the side it came from (two skin sheets touch in a crease), so the shape stays and
    only the spacing changes.
    A move that would turn a face away from the way its bone points it (turns, one rotation per
    face), or shrink one already under RELAX_AREA_FLOOR of its rest area, is not made; a face that
    starts turned over may turn back. Vertices outside the region do not move.
    """
    free = np.flatnonzero(region > 0)
    # Work on the part of the mesh around the region only; the rest cannot change the result.
    low, high = posed[free].min(axis=0) - RELAX_MARGIN_M, posed[free].max(axis=0) + RELAX_MARGIN_M
    close = np.all((posed >= low) & (posed <= high), axis=1)
    kept = [i for i, p in enumerate(mesh.polygons) if any(close[v] for v in p.vertices)]
    faces, turns = [mesh.polygons[i].vertices[:] for i in kept], turns[kept]
    moving = np.zeros(len(posed), dtype=bool)
    moving[free] = True
    # Springs: every edge, and both diagonals of every quad so a face cannot shear flat.
    edges = np.array([e.vertices[:] for e in mesh.edges if moving[e.vertices[0]] or moving[e.vertices[1]]]
                     + [pair for f in faces if len(f) == 4 for pair in ((f[0], f[2]), (f[1], f[3]))
                        if moving[pair[0]] or moving[pair[1]]])
    tree = BVHTree.FromPolygons([Vector(v) for v in posed], faces)
    a, b = edges[:, 0], edges[:, 1]
    rest_len = np.maximum(np.linalg.norm(rest[a] - rest[b], axis=1), 1e-9)
    stiffness = (1.0 / rest_len)[:, None]
    total = np.zeros((len(posed), 1))
    np.add.at(total, a, stiffness)
    np.add.at(total, b, stiffness)
    normals = np.zeros_like(posed)  # the side of the surface each vertex is on
    for face in faces:
        corners = posed[list(face)]
        normal = np.cross(corners - np.roll(corners, 1, axis=0), np.roll(corners, -1, axis=0) - corners).sum(axis=0)
        normals[list(face)] += normal
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    around = {int(i): [] for i in free}  # faces at each free vertex
    for f, face in enumerate(faces):
        for v in face:
            if v in around:
                around[v].append(f)
    index = [np.array(face) for face in faces]

    def vector(f, co):  # Newell normal: direction is the normal, length twice the area
        corners = co[index[f]]
        return np.cross(corners, np.roll(corners, -1, axis=0)).sum(axis=0)

    rest_vector = np.array([vector(f, rest) for f in range(len(faces))])
    rest_area = np.linalg.norm(rest_vector, axis=1)
    facing = np.einsum("fij,fj->fi", turns, rest_vector)  # the normal each face's bone gives it
    now = posed.copy()
    for _ in range(passes):
        along = now[a] - now[b]
        along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-12)
        goal = np.zeros_like(now)
        np.add.at(goal, a, stiffness * (now[b] + rest_len[:, None] * along))
        np.add.at(goal, b, stiffness * (now[a] - rest_len[:, None] * along))
        goal /= np.maximum(total, 1e-12)
        for i in free:
            moved = Vector(now[i] + RELAX_STEP * (goal[i] - now[i]))
            side = Vector(normals[i])
            hits = [h for h in tree.find_nearest_range(moved, RELAX_REACH_M) if h[1].dot(side) > 0]
            if not hits:
                continue
            # Nearest; on a tie (a point on an edge two faces share) the lower face, whatever the tree's order.
            location, normal, _, _ = min(hits, key=lambda h: (round(h[3], 7), kept[h[2]]))
            before = [vector(f, now) for f in around[int(i)]]
            old = now[i].copy()
            now[i] = location
            for f, was in zip(around[int(i)], before):
                new = vector(f, now)
                size, was_size = np.linalg.norm(new), np.linalg.norm(was)
                turned = new.dot(facing[f]) <= 0 < was.dot(facing[f])
                if turned or (size < was_size and size < RELAX_AREA_FLOOR * rest_area[f]):
                    now[i] = old
                    break
            else:
                normals[i] = normal
    return now


def _set_key(obj, name, delta):
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    old = obj.data.shape_keys.key_blocks.get(name)
    if old:
        obj.shape_key_remove(old)
    key = obj.shape_key_add(name=name, from_mix=False)
    basis = np.array([v.co for v in obj.data.shape_keys.key_blocks[0].data])
    key.data.foreach_set("co", (basis + delta).ravel())
    key.value = 0.0
    return key


def _drive(key, rig, entry, side):
    key.driver_remove("value")
    driver = key.driver_add("value").driver
    driver.type = "SCRIPTED"
    var = driver.variables.new()
    var.name, var.type = "swing", "TRANSFORMS"
    target = var.targets[0]
    target.id, target.bone_target = rig, f"{entry['bone']}_{side}"
    reading = "W" if entry["axis"] == "curl" else entry["axis"]  # W: the whole swing angle, any direction
    target.transform_type, target.rotation_mode = f"ROT_{reading}", "SWING_TWIST_Y"
    target.transform_space = "LOCAL_SPACE"
    sign, start, end = _sign(entry, side), entry["start"], entry["angle"]
    driver.expression = f"min(max(({sign:+.1f} * swing - {start}) / {end - start:.4f}, 0.0), 1.0)"


def build(spec):
    """Rebuild every corrective key on every listed mesh. Returns per-key vertex counts and size."""
    data = recipe()
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    deform = [b.name for b in rig.data.bones if b.use_deform]
    objects = [bpy.data.objects[n] for n in data["meshes"] if n in bpy.data.objects]
    if rig.animation_data:
        rig.animation_data.action = None

    # Start clean: no old correctives, and other modifiers (masks, subdivision) off so vertex
    # order matches the mesh. Face keys stay as they are (all zero at rest).
    switched = []
    for obj in objects:
        for key in [k for k in (obj.data.shape_keys.key_blocks if obj.data.shape_keys else [])
                    if k.name.startswith(PREFIX)]:
            key.driver_remove("value")
            obj.shape_key_remove(key)
        for m in obj.modifiers:
            if m.type != "ARMATURE" and m.show_viewport:
                switched.append(m)
                m.show_viewport = False
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    _update()
    rest = {o.name: _evaluated(o) for o in objects}
    weights = {o.name: _skin_weights(o, deform) for o in objects}

    report = {}
    try:
        for name, entry in _entries(data):
            for side in ("l", "r"):
                for obj in objects:
                    region = _region(rig, entry, side, rest[obj.name], weights[obj.name], deform)
                    if not region.any():
                        continue
                    for bone in rig.pose.bones:
                        bone.matrix_basis.identity()
                    _update()
                    smooth = _smoothed(obj, region, entry["iterations"])
                    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
                        bpy.ops.object.correctivesmooth_bind(modifier=smooth.name)
                    _sculpt_pose(rig, entry, side)
                    target = _evaluated(obj)
                    obj.modifiers.remove(smooth)
                    _update()
                    posed = _evaluated(obj)  # with the keys built so far at their driven values
                    matrices = _skin_matrices(rig, deform, weights[obj.name])
                    if obj.name in entry.get("relax", {}).get("meshes", []):
                        target = _relax_strain(target, rest[obj.name], obj.data, region, entry["relax"]["passes"],
                                               _face_turns(rig, deform, weights[obj.name], obj.data))
                    # Stored in rest space, as what is still missing after the earlier keys.
                    inverse = np.linalg.inv(matrices)
                    delta = (np.einsum("vij,vj->vi", inverse, np.c_[target, np.ones(len(target))])
                             - np.einsum("vij,vj->vi", inverse, np.c_[posed, np.ones(len(posed))]))[:, :3]
                    delta[region == 0] = 0.0
                    key = _set_key(obj, key_name(name, side), delta)
                    _drive(key, rig, entry, side)
                    size = np.linalg.norm(delta, axis=1)
                    report[f"{obj.name}:{key.name}"] = {"vertices": int((size > 1e-5).sum()),
                                                        "max_mm": round(float(size.max()) * 1000, 1)}
    finally:
        for obj in objects:
            group = obj.vertex_groups.get(REGION_GROUP)
            if group:
                obj.vertex_groups.remove(group)
        for m in switched:
            m.show_viewport = True
        for bone in rig.pose.bones:
            bone.matrix_basis.identity()
        _update()
    return report
