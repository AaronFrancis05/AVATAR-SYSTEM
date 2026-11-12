"""A8: pose correctives from specs/correctives.yaml, built by script and driven by joint angles.

Linear skinning thins and pinches the skin at a deep elbow bend and at the shoulder when the
arm lifts or swings forward. For each entry and side this poses one bone about one local axis,
lets Blender's Corrective Smooth relax the skin near the joint, maps that posed shape back to
rest space through each vertex's inverse skinning matrix, and stores the difference as a shape
key. A driver turns the key on with the same swing reading the spec gives the web player.

    build(spec)  # from build_avatar.py --only correctives
"""
import bpy
import numpy as np
from mathutils import Euler

import conventions as cv

PREFIX = "corr_"
REGION_GROUP = "_corrective_region"


def recipe():
    """specs/correctives.yaml, shared by every avatar."""
    return cv.read_yaml(cv.repo_root() / "specs" / "correctives.yaml")


def key_name(name, side):
    return f"{PREFIX}{name}_{side}"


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


def _sign(entry, side):
    return -1.0 if side == "r" and entry["axis"] == "Z" else 1.0


def _sculpt_pose(rig, entry, side):
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    bone = rig.pose.bones[f"{entry['bone']}_{side}"]
    angles = {"X": (1, 0, 0), "Z": (0, 0, 1)}[entry["axis"]]
    amount = entry["angle"] * _sign(entry, side)
    bone.matrix_basis = Euler([a * amount for a in angles], "XYZ").to_matrix().to_4x4()
    _update()


def _region(rig, entry, side, rest):
    centre = np.array(rig.data.bones[f"{entry['joint']}_{side}"].head_local)
    inner, outer = entry["radius"]
    t = np.clip((outer - np.linalg.norm(rest - centre, axis=1)) / (outer - inner), 0.0, 1.0)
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
    target.transform_type, target.rotation_mode = f"ROT_{entry['axis']}", "SWING_TWIST_Y"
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
        for name, entry in data["correctives"].items():
            for side in ("l", "r"):
                for obj in objects:
                    region = _region(rig, entry, side, rest[obj.name])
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
                    matrices = _skin_matrices(rig, deform, weights[obj.name])
                    homogeneous = np.c_[target, np.ones(len(target))]
                    delta = np.einsum("vij,vj->vi", np.linalg.inv(matrices), homogeneous)[:, :3] - rest[obj.name]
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
