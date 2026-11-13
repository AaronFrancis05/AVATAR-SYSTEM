"""A8 check: humanoid map, skin weights and the 12 MO-RIG-TEST poses, measured and rendered.

    blender AV-01_Amara.blend --background --python rig_check.py -- --id AV-01 --out <folder> [--twist-share 0.0]
        [--no-render] [--no-audit] [--baseline <rig_check.json>]

Humanoid: the spec map against the rig, the map stored in the VRM add-on, the add-on's own
validator, and the add-on's automatic mapping. Weights, at rest: vertices with no bone weight,
vertices with more than 4 bone influences (web skinning keeps 4), weights far from their bone in
the hierarchy, and how many joint vertices blend parent and child at shoulders, elbows, wrists
and finger knuckles. Poses (from MO-RIG-TEST, or built live with --twist-share): per region,
edge stretch, face area loss, folded faces, wrist and elbow girth (candy-wrapper), visible skin
from under the cloth that comes out through it (poke-through), masked skin no cloth covers
any more (holes, since the body is masked under clothes), one arm inside the other, and forearm
or hand inside the clothes.
See-through audit (renders, skipped by --no-render or --no-audit): each pose from AUDIT_VIEWS with
back faces drawn magenta, once as it renders and once with the body unmasked under the outfit.
More magenta with the mask on means a camera sees inside the body or the clothes, which the
vertex counts above can miss.
--baseline compares against an earlier rig_check.json, prints every measure that got worse and
exits 1 if there is one.
Writes rig_check.json and rig_sheet.png (body view over a left-hand close-up per pose).
Nothing is saved to the .blend.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import rig_poses  # noqa: E402
from build_avatar import (HIDE_RAY_M, POKE_DEPTH_M, cloth_side, covered_by_cloth,  # noqa: E402
                          garment_footprint, outfit_garments, render_subdivision, vertex_neighbours,
                          vrm_bone_attr)

W = 512
COLUMNS = 6
MAX_INFLUENCES = 4
# Flags. A region is flagged when more than REGION_PCT % of its edges or faces cross a limit; the
# single worst edge and face are reported too, but one bad edge in a crease does not flag.
EDGE_RANGE = (0.5, 2.0)    # deformed / rest edge length
AREA_MIN = 0.2             # deformed / rest face area
REGION_PCT = 1.0
GIRTH_MIN = 0.8            # mean ring radius about the bone axis, deformed / rest: candy-wrapper
TWIST_MIN_DEG = 20         # ...only counted when the joint is twisted, since a bend also narrows it
HOLE_MAX = 0               # masked skin vertices no cloth hides (a see-through hole)
POKE_MAX = 0
HEM_RINGS = 3              # rings of skin next to a garment opening, reported but not flagged
JOINT_RADIUS = {"shoulder": 0.09, "elbow": 0.07, "wrist": 0.05}
JOINT_CHILD = {"shoulder": "upperarm", "elbow": "lowerarm", "wrist": "hand"}
JOINT_PARENT = {"shoulder": "clavicle", "elbow": "upperarm", "wrist": "lowerarm"}
RING_HALF_WIDTH = 0.012
# Arm through arm or cloth: a vertex behind the nearest surface (within the search radius) by more
# than OVERLAP_DEPTH_M. A lone vertex at a thin crease can read as behind, so a few are allowed.
FOREARM_BONES = ("lowerarm", "hand", "thumb") + rig_poses.FINGERS
OVERLAP_SEARCH_M = 0.04
OVERLAP_DEPTH_M = 0.002
OVERLAP_MAX = 3
GARMENT_MIN_FACES = 20     # a joint region (cloth or visible skin) needs this many faces to be measured
# See-through audit: camera (azimuth, elevation) in degrees about the figure; 0, 0 is the front.
AUDIT_VIEWS = ((0, 0), (90, 0), (180, 0), (270, 0), (0, 45), (180, 45), (0, -35), (180, -35))
AUDIT_W = 768
AUDIT_TARGET = (0, 0, 1.1)
AUDIT_DISTANCE = 3.6
OUTFIT_MASK = "Hide under outfit"
SEE_THROUGH_MAX_PX = 0     # extra back-face pixels with the outfit mask on, summed over the views
WORSE_PCT = 0.5            # --baseline: points a percentage may rise before the region counts as worse
WORSE_KEYS = (("edge_out_pct", WORSE_PCT), ("area_out_pct", WORSE_PCT), ("folded_pct", WORSE_PCT),
              ("vertices", 0), ("exposed_covered_vertices", 0), ("px", 0))


def arg(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


# ---- humanoid ---------------------------------------------------------------------------------

def check_humanoid(spec, rig):
    humanoid = spec["rig"].get("humanoid_map") or {}
    bones = rig.data.vrm_addon_extension.vrm1.humanoid.human_bones
    stored = {k: getattr(bones, vrm_bone_attr(k)).node.bone_name for k in humanoid}
    result = {
        "mapped": len(humanoid),
        "missing_in_rig": sorted(b for b in humanoid.values() if b not in rig.data.bones),
        "stored_differs": {k: v for k, v in stored.items() if v != humanoid[k]},
        "validator_errors": list(bones.error_messages()),
        "unmapped_bones": sorted(set(rig.data.bones.keys()) - set(humanoid.values())),
    }
    bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)
    auto = {k: getattr(bones, vrm_bone_attr(k)).node.bone_name for k in humanoid}
    result["auto_assign_differs"] = {k: {"auto": auto[k], "spec": v} for k, v in humanoid.items() if auto[k] != v}
    for k, v in humanoid.items():
        getattr(bones, vrm_bone_attr(k)).node.bone_name = v
    for side, name in (("left", "l"), ("right", "r")):
        result[f"hand_bones_{side}"] = sum(1 for b in rig.data.bones if b.name.endswith(f"_{name}")
                                          and b.name.split("_")[0] in rig_poses.FINGERS + ("thumb",))
    return result


# ---- weights ----------------------------------------------------------------------------------

def weight_matrix(obj, bone_names):
    """Dense (vertices x bones) deform weights, bones in `bone_names` order."""
    column = {g.index: bone_names.index(g.name) for g in obj.vertex_groups if g.name in bone_names}
    weights = np.zeros((len(obj.data.vertices), len(bone_names)), dtype=np.float32)
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group in column:
                weights[v.index, column[g.group]] = g.weight
    return weights


def skin_mask(body):
    """Real skin vertices: the MPFB 'body' group, not the masked helper geometry."""
    index = body.vertex_groups["body"].index
    return np.array([any(g.group == index and g.weight > 0.5 for g in v.groups) for v in body.data.vertices])


def segment_distance(points, a, b):
    ab = b - a
    t = np.clip(((points - a) @ ab) / max(ab @ ab, 1e-12), 0.0, 1.0)
    return np.linalg.norm(points - (a + t[:, None] * ab), axis=1)


def hierarchy_steps(rig, names):
    def chain(n):
        out, bone = [], rig.data.bones[n]
        while bone:
            out.append(bone.name)
            bone = bone.parent
        return out
    chains = {n: chain(n) for n in names}
    steps = np.zeros((len(names), len(names)), dtype=np.int32)
    for i, a in enumerate(names):
        for j, b in enumerate(names):
            common = next(x for x in chains[a] if x in chains[b])
            steps[i, j] = chains[a].index(common) + chains[b].index(common)
    return steps


def check_weights(rig, meshes, body, bone_names, weights, rest, skin):
    report = {"meshes": {}}
    for obj in meshes:
        w = weights[obj.name]
        counts = (w > 0).sum(axis=1)
        total = np.maximum(w.sum(axis=1), 1e-9)
        dropped = np.where(counts > MAX_INFLUENCES,
                           1.0 - np.sort(w, axis=1)[:, ::-1][:, :MAX_INFLUENCES].sum(axis=1) / total, 0.0)
        report["meshes"][obj.name] = {
            "vertices": len(w),
            "no_bone_weight": int((counts == 0).sum()),
            "over_4_influences": int((counts > MAX_INFLUENCES).sum()),
            "max_weight_lost_at_4": round(float(dropped.max()), 3),
        }
    # Stray weights: a weight over 0.1 on a bone more than 2 hierarchy steps from the bone the
    # vertex sits closest to (siblings, such as two fingers, are 2 steps apart).
    w, pts = weights[body.name][skin], rest[skin]
    heads = {n: np.array(rig.data.bones[n].head_local) for n in bone_names}
    tails = {n: np.array(rig.data.bones[n].tail_local) for n in bone_names}
    dist = np.stack([segment_distance(pts, heads[n], tails[n]) for n in bone_names], axis=1)
    nearest = dist.argmin(axis=1)
    steps = hierarchy_steps(rig, bone_names)
    stray = {}
    for j, name in enumerate(bone_names):
        bad = (w[:, j] > 0.1) & (steps[nearest, j] > 2)
        if bad.any():
            stray[name] = {"vertices": int(bad.sum()), "max_weight": round(float(w[bad, j].max()), 3),
                           "near": sorted({bone_names[k] for k in nearest[bad]})[:4]}
    report["stray_weights"] = stray
    # Joint blending: of the skin within the joint radius, the share weighted to both bones.
    norm = w / np.maximum(w.sum(axis=1, keepdims=True), 1e-9)
    blend = {}
    for side in ("l", "r"):
        for joint, child in JOINT_CHILD.items():
            parent = f"{JOINT_PARENT[joint]}_{side}"
            near = np.linalg.norm(pts - heads[f"{child}_{side}"], axis=1) < JOINT_RADIUS[joint]
            i, k = bone_names.index(parent), bone_names.index(f"{child}_{side}")
            mixed = near & (norm[:, i] > 0.1) & (norm[:, k] > 0.1)
            blend[f"{joint}_{side}"] = round(float(mixed.sum() / max(near.sum(), 1)), 2)
        knuckles = []
        for finger in rig_poses.FINGERS + ("thumb",):
            for a, b in (("hand", f"{finger}_01"), (f"{finger}_01", f"{finger}_02"), (f"{finger}_02", f"{finger}_03")):
                pa, pb = f"{a}_{side}", f"{b}_{side}"
                near = np.linalg.norm(pts - heads[pb], axis=1) < 0.012
                i, k = bone_names.index(pa), bone_names.index(pb)
                if near.any():
                    knuckles.append(float(((norm[near, i] > 0.1) & (norm[near, k] > 0.1)).mean()))
        blend[f"knuckles_{side}"] = round(float(np.mean(knuckles)), 2) if knuckles else None
    report["joint_blend_share"] = blend
    return report


# ---- deformation ------------------------------------------------------------------------------

def evaluated(obj):
    graph = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(graph)
    mesh = ev.to_mesh()
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    nor = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    mesh.vertices.foreach_get("normal", nor)
    ev.to_mesh_clear()
    m = np.array(obj.matrix_world)
    co, nor = co.reshape(-1, 3), nor.reshape(-1, 3)
    return co @ m[:3, :3].T + m[:3, 3], nor @ m[:3, :3].T


def topology(mesh):
    edges = np.empty(len(mesh.edges) * 2, dtype=np.int64)
    mesh.edges.foreach_get("vertices", edges)
    faces = [tuple(p.vertices) for p in mesh.polygons]
    return edges.reshape(-1, 2), faces


def face_vectors(co, faces):
    """Newell normal per polygon: direction is the normal, length is twice the area."""
    out = np.zeros((len(faces), 3))
    for n in (3, 4):
        idx = [i for i, f in enumerate(faces) if len(f) == n]
        if not idx:
            continue
        f = np.array([faces[i] for i in idx])
        p, q = co[f], co[np.roll(f, -1, axis=1)]
        out[idx] = np.cross(p, q).sum(axis=1)
    return out


def bone_matrices(rig, bone_names):
    """Armature-space deform matrix per bone: pose @ rest^-1."""
    return np.stack([np.array(rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted())
                     for n in bone_names])


def girth(rest, now, ring, rest_axis, now_axis):
    def radius(points, axis):
        a, b = axis
        d = (b - a) / np.linalg.norm(b - a)
        v = points - a
        return np.linalg.norm(v - np.outer(v @ d, d), axis=1).mean()
    return float(radius(now[ring], now_axis) / max(radius(rest[ring], rest_axis), 1e-9))


def twist_deg(rig, name):
    """Roll of a bone about its own axis relative to its parent: swing-twist split of matrix_basis."""
    q = rig.pose.bones[name].matrix_basis.to_quaternion()
    return math.degrees(2.0 * math.atan2(q.y, q.w)) if abs(q.w) > 1e-9 or q.y else 0.0


def shown_by_masks(obj):
    """Vertices the object's Mask modifiers keep: the skin a render can show."""
    kept = np.ones(len(obj.data.vertices), dtype=bool)
    for mask in [m for m in obj.modifiers if m.type == "MASK" and m.vertex_group in obj.vertex_groups]:
        index = obj.vertex_groups[mask.vertex_group].index
        member = np.array([any(g.group == index and g.weight > mask.threshold for g in v.groups)
                           for v in obj.data.vertices])
        kept &= ~member if mask.invert_vertex_group else member
    return kept


class Regions:
    """Visible skin vertex sets per side for shoulder, elbow, wrist and fingers, fixed at rest.

    Skin the outfit mask hides is left out of the joint measures: it never renders, and the
    cloth over it is measured instead (GarmentRegions).
    """

    def __init__(self, rig, rest, skin, weights, bone_names, shown=None):
        self.sets, self.rings = {}, {}
        seen = skin if shown is None else skin & shown
        for side in ("l", "r"):
            for joint, child in JOINT_CHILD.items():
                h = np.array(rig.data.bones[f"{child}_{side}"].head_local)
                self.sets[f"{joint}_{side}"] = seen & (np.linalg.norm(rest - h, axis=1) < JOINT_RADIUS[joint])
            fingers = [bone_names.index(b) for b in bone_names if b.endswith(f"_{side}")
                       and b.split("_")[0] in rig_poses.FINGERS + ("thumb",)]
            self.sets[f"fingers_{side}"] = seen & (weights[:, fingers].sum(axis=1) > 0.3)
            for joint in ("elbow", "wrist"):  # ring across the joint, on the parent bone's axis
                parent = rig.data.bones[f"{JOINT_PARENT[joint]}_{side}"]
                a, b = np.array(parent.head_local), np.array(parent.tail_local)
                d = (b - a) / np.linalg.norm(b - a)
                along = (rest - b) @ d
                radial = np.linalg.norm((rest - b) - np.outer(along, d), axis=1)
                self.rings[f"{joint}_{side}"] = (skin & (np.abs(along) < RING_HALF_WIDTH) & (radial < 0.08),
                                                 f"{JOINT_PARENT[joint]}_{side}")
        # Whole arm and forearm-to-fingertips per side, by each vertex's strongest bone.
        strongest = np.array(bone_names)[weights.argmax(axis=1)]
        self.arm, self.fore = {}, {}
        for side in ("l", "r"):
            kind = np.array([n.split("_")[0] if n.endswith(f"_{side}") else "" for n in strongest])
            self.fore[side] = skin & np.isin(kind, FOREARM_BONES)
            self.arm[side] = self.fore[side] | (skin & (kind == "upperarm"))


class GarmentRegions:
    """Cloth vertex sets around the shoulders and elbows, for a garment skinned to the rig.

    The garment's posed shape is computed here by linear skinning from its own weights (what
    the Armature modifier does), so it matches the base mesh even with render subdivision on.
    The driven corrective keys are added first, as Blender applies them before the armature.
    """

    def __init__(self, rig, garment, bone_names):
        self.name, self.object = garment.name, garment
        self.rest, _ = evaluated(garment)  # call at rest with only the Armature modifier on
        # Driven corrective keys move the cloth before skinning, as the Armature modifier sees it.
        blocks = garment.data.shape_keys.key_blocks if garment.data.shape_keys else []
        rot = np.array(garment.matrix_world)[:3, :3]
        self.keys = {}
        for block in blocks:
            if block.name.startswith("corr_"):
                co, basis = np.empty(len(self.rest) * 3), np.empty(len(self.rest) * 3)
                block.data.foreach_get("co", co)
                block.relative_key.data.foreach_get("co", basis)
                self.keys[block.name] = (co - basis).reshape(-1, 3) @ rot.T
        weights = weight_matrix(garment, bone_names)
        self.weights = weights / np.maximum(weights.sum(axis=1, keepdims=True), 1e-9)
        self.edges, self.faces = topology(garment.data)
        self.rest_faces = face_vectors(self.rest, self.faces)
        self.dominant = self.weights[np.array([f[0] for f in self.faces])].argmax(axis=1)
        self.sets, self.face_sets = {}, {}
        for side in ("l", "r"):
            for joint in ("shoulder", "elbow"):
                h = np.array(rig.data.bones[f"{JOINT_CHILD[joint]}_{side}"].head_local)
                verts = np.linalg.norm(self.rest - h, axis=1) < JOINT_RADIUS[joint]
                faces = np.array([all(verts[i] for i in f) for f in self.faces])
                if faces.sum() >= GARMENT_MIN_FACES:
                    self.sets[f"{joint}_{side}"], self.face_sets[f"{joint}_{side}"] = verts, faces

    def corrective_offset(self):
        """Sum of the corrective keys at their current (driven) values, in world axes."""
        if not self.keys:
            return 0.0
        graph = bpy.context.evaluated_depsgraph_get()
        blocks = self.object.evaluated_get(graph).data.shape_keys.key_blocks
        return sum(blocks[name].value * delta for name, delta in self.keys.items())

    def measure(self, mats):
        skinned = np.einsum("vb,bij->vij", self.weights, mats)
        shaped = self.rest + self.corrective_offset()
        now = np.einsum("vij,vj->vi", skinned, np.c_[shaped, np.ones(len(shaped))])[:, :3]
        stats = surface_stats(self.rest, now, self.edges, self.faces, self.rest_faces, self.dominant, mats)
        return {f"{self.name.lower()}_{n}": region_row(stats, self.edges, verts, self.face_sets[n])
                for n, verts in self.sets.items()}


def surface_stats(rest, now, edges, faces, rest_faces, dominant, mats):
    """Per-edge length ratio, per-face area ratio and folded faces, posed against rest."""
    now_faces = face_vectors(now, faces)
    expected = np.einsum("fij,fj->fi", mats[dominant][:, :3, :3], rest_faces)
    rest_len = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    now_len = np.linalg.norm(now[edges[:, 0]] - now[edges[:, 1]], axis=1)
    return {"edge_ratio": now_len / np.maximum(rest_len, 1e-9),
            "area_ratio": np.linalg.norm(now_faces, axis=1) / np.maximum(np.linalg.norm(rest_faces, axis=1), 1e-12),
            "folded": np.einsum("fi,fi->f", expected, now_faces) < 0}


def region_row(stats, edges, verts, f):
    """Stretch, collapse and fold for one region, flagged past REGION_PCT."""
    e = verts[edges[:, 0]] & verts[edges[:, 1]]
    edge_ratio, area_ratio, folded = stats["edge_ratio"][e], stats["area_ratio"][f], stats["folded"][f]
    bad_edges = (edge_ratio < EDGE_RANGE[0]) | (edge_ratio > EDGE_RANGE[1])
    row = {"edges": int(e.sum()), "faces": int(f.sum()),
           "edge_min": round(float(edge_ratio.min()), 2) if e.any() else 1.0,
           "edge_max": round(float(edge_ratio.max()), 2) if e.any() else 1.0,
           "edge_out_pct": round(100 * float(bad_edges.mean()), 1) if e.any() else 0.0,
           "area_min": round(float(area_ratio.min()), 2) if f.any() else 1.0,
           "area_out_pct": round(100 * float((area_ratio < AREA_MIN).mean()), 1) if f.any() else 0.0,
           "folded": int(folded.sum()), "folded_pct": round(100 * float(folded.mean()), 1) if f.any() else 0.0}
    row["flags"] = [flag for flag, key in (("stretch", "edge_out_pct"), ("collapse", "area_out_pct"),
                                           ("fold", "folded_pct")) if row[key] > REGION_PCT]
    return row


def measure_pose(rig, body, regions, topo, rest, rest_faces, dominant, bone_names, hidden, watched, garments,
                 cloth=()):
    edges, faces = topo
    now, normals = evaluated(body)
    mats = bone_matrices(rig, bone_names)
    stats = surface_stats(rest, now, edges, faces, rest_faces, dominant, mats)
    if not hasattr(regions, "faces"):
        regions.faces = {n: np.array([all(v[i] for i in face) for face in faces]) for n, v in regions.sets.items()}
    out = {}
    for name, verts in regions.sets.items():
        if regions.faces[name].sum() < GARMENT_MIN_FACES:  # e.g. the sliver of skin the shirt leaves at a shoulder
            continue
        row = region_row(stats, edges, verts, regions.faces[name])
        flags = row.pop("flags")
        if name in regions.rings:
            ring, parent = regions.rings[name]
            bone = rig.data.bones[parent]
            pose_bone = rig.pose.bones[parent]
            row["girth"] = round(girth(rest, now, ring, (np.array(bone.head_local), np.array(bone.tail_local)),
                                       (np.array(pose_bone.head), np.array(pose_bone.tail))), 2)
            row["twist_deg"] = round(twist_deg(rig, f"{JOINT_CHILD[name.split('_')[0]]}_{name[-1]}"))
        if row.get("girth", 1.0) < GIRTH_MIN and abs(row.get("twist_deg", 0)) > TWIST_MIN_DEG:
            flags.append("candy-wrapper")
        row["flags"] = flags
        out[name] = row
    for garment in cloth:
        out.update(garment.measure(mats))
    # Masked skin no cloth is over or touching any more (a see-through hole), and unmasked skin
    # in the outfit's footprint now outside the cloth (poke-through), as the build measures it.
    graph = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(g, graph) for g in garments]

    exposed = sum(1 for i in hidden if not covered_by_cloth(trees, Vector(now[i]), Vector(normals[i]).normalized()))

    def outside_cloth(i):
        p, n = Vector(now[i]), Vector(normals[i]).normalized()
        dist, side = cloth_side(trees, p)
        return side > 0 and dist < POKE_DEPTH_M and not any(
            t.ray_cast(p + n * 0.001, n, HIDE_RAY_M)[0] is not None for t in trees)

    poked = [i for i in watched[0] if outside_cloth(i)]
    out["garment_holes"] = {"exposed_covered_vertices": exposed}
    out["poke_through"] = {"vertices": len(poked), "hem_band": sum(1 for i in watched[1] if outside_cloth(i)),
                           "flags": ["poke-through"] if len(poked) > POKE_MAX else []}
    if poked:
        out["poke_through"]["centroid"] = [round(float(x), 3) for x in now[poked].mean(axis=0)]
    # Arm through arm, and forearm or hand through the clothes (a crossed or folded arm pose).
    if not hasattr(regions, "arm_faces"):
        regions.arm_faces = {s: [f for f in faces if all(regions.arm[s][i] for i in f)] for s in ("l", "r")}
    points = [Vector(p) for p in now]
    for src, dst in (("l", "r"), ("r", "l")):
        tree = BVHTree.FromPolygons(points, regions.arm_faces[dst])
        out[f"arm_{src}_into_arm_{dst}"] = inside(now, np.flatnonzero(regions.arm[src]), [tree], "arm-overlap")
    for side in ("l", "r"):
        out[f"forearm_{side}_into_cloth"] = inside(now, np.flatnonzero(regions.fore[side]), trees, "arm-into-cloth")
    return out


def inside(now, verts, trees, flag):
    """Vertices behind the nearest surface of any tree, deeper than OVERLAP_DEPTH_M."""
    deep = []
    for i in verts:
        p = Vector(now[i])
        for tree in trees:
            loc, normal, _, dist = tree.find_nearest(p, OVERLAP_SEARCH_M)
            if loc is not None and (p - loc).dot(normal) < 0 and dist > OVERLAP_DEPTH_M:
                deep.append((i, dist))
                break
    row = {"vertices": len(deep), "depth_mm": round(1000 * max((d for _, d in deep), default=0.0), 1),
           "flags": [flag] if len(deep) > OVERLAP_MAX else []}
    if deep:
        row["centroid"] = [round(float(x), 3) for x in now[[i for i, _ in deep]].mean(axis=0)]
    return row


# ---- render -----------------------------------------------------------------------------------

def stage():
    scene = bpy.context.scene
    target = Vector((0, 0, 1.15))
    for n, loc, e, sz in (("key", (-1.5, -2.2, 2.4), 120, 1.5), ("fill", (1.8, -2.0, 1.4), 45, 2.0),
                          ("top", (0, -0.8, 3.0), 40, 2.0)):
        light = bpy.data.lights.new(n, "AREA")
        light.energy, light.size, light.use_temperature, light.temperature = e, sz, True, 5600
        obj = bpy.data.objects.new(n, light)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (target - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("grey")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.3, 0.3, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.35
    scene.world = world
    camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 50
    camera.rotation_euler = (math.pi / 2, 0, 0)
    label = bpy.data.objects.new("label", bpy.data.curves.new("label", "FONT"))
    scene.collection.objects.link(label)
    label.parent = camera
    label.data.size = 0.04
    label.data.align_x = "CENTER"
    label.location = (0, -0.31, -1.0)
    ink = bpy.data.materials.new("ink")
    ink.use_nodes = True
    emit = ink.node_tree.nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value = (1, 1, 1, 1)
    ink.node_tree.links.new(emit.outputs[0], ink.node_tree.nodes["Material Output"].inputs[0])
    label.data.materials.append(ink)
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = W
    return camera, label


def render(path):
    scene = bpy.context.scene
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    pixels = np.array(image.pixels[:], dtype=np.float32).reshape(image.size[1], image.size[0], 4)
    bpy.data.images.remove(image)
    return pixels


def audit_material():
    """Flat override: front faces black, back faces magenta."""
    mat = bpy.data.materials.new("audit")
    mat.use_nodes = True
    mat.use_backface_culling = False
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    front, back = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeEmission")
    front.inputs[0].default_value, back.inputs[0].default_value = (0, 0, 0, 1), (1, 0, 1, 1)
    mix, geometry = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeNewGeometry")
    links.new(geometry.outputs["Backfacing"], mix.inputs[0])
    links.new(front.outputs[0], mix.inputs[1])
    links.new(back.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], nodes["Material Output"].inputs[0])
    return mat


class audit_render:
    """Context: flat back-face material on everything, exact colours, one sample, AUDIT_W pixels."""

    def __enter__(self):
        scene, layer = bpy.context.scene, bpy.context.view_layer
        self.saved = (scene.view_settings.view_transform, scene.view_settings.look, scene.eevee.taa_render_samples,
                      scene.render.resolution_x, scene.render.resolution_y, scene.render.filter_size)
        self.material = audit_material()
        layer.material_override = self.material
        scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
        scene.eevee.taa_render_samples = 1
        scene.render.resolution_x = scene.render.resolution_y = AUDIT_W
        scene.render.filter_size = 0.01
        return self

    def __exit__(self, *exc):
        scene = bpy.context.scene
        bpy.context.view_layer.material_override = None
        bpy.data.materials.remove(self.material)
        (scene.view_settings.view_transform, scene.view_settings.look, scene.eevee.taa_render_samples,
         scene.render.resolution_x, scene.render.resolution_y, scene.render.filter_size) = self.saved


def audit_pose(body, out, name, camera):
    """Back-face pixels per view, as rendered and with the body unmasked under the outfit."""
    target = Vector(AUDIT_TARGET)
    mask = body.modifiers.get(OUTFIT_MASK)
    views = []
    for azimuth, elevation in AUDIT_VIEWS:
        a, e = math.radians(azimuth), math.radians(elevation)
        camera.location = target + AUDIT_DISTANCE * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e),
                                                            math.sin(e)))
        camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
        count = {}
        for state in ("masked", "unmasked"):
            if mask:
                mask.show_render = state == "masked"
            pixels = render(out / f"audit_{name}_{azimuth}_{elevation}_{state}.png")
            count[state] = int(((pixels[:, :, 0] > 0.6) & (pixels[:, :, 1] < 0.4) & (pixels[:, :, 2] > 0.6)).sum())
        if mask:
            mask.show_render = True
        views.append({"view": [azimuth, elevation], "masked": count["masked"], "unmasked": count["unmasked"],
                      "extra": max(count["masked"] - count["unmasked"], 0)})
    px = sum(v["extra"] for v in views)
    return {"px": px, "views": [v for v in views if v["extra"]],
            "flags": ["see-through"] if px > SEE_THROUGH_MAX_PX else []}


def worse_than(baseline, poses):
    """Measures that rose against an earlier report: a new flag, more bad edges or faces, more vertices."""
    out = []
    for pose, rows in poses.items():
        for region, row in rows.items():
            old = baseline.get(pose, {}).get(region)
            if not isinstance(row, dict) or not isinstance(old, dict):
                continue
            for flag in sorted(set(row.get("flags", [])) - set(old.get("flags", []))):
                out.append(f"{pose} {region}: new flag {flag}")
            for key, slack in WORSE_KEYS:
                if key in row and key in old and row[key] > old[key] + slack:
                    out.append(f"{pose} {region}: {key} {old[key]} -> {row[key]}")
    return out


def render_pose(rig, out, name, camera, label, flagged):
    camera.location = (0, -3.6, 1.1)
    label.data.body = f"{name}  [{', '.join(flagged)}]" if flagged else name
    label.hide_render = False
    body_tile = render(out / f"rig_{name}.png")
    hand = rig.pose.bones["hand_l"]
    centre = (hand.head + rig.pose.bones["middle_03_l"].tail) / 2
    camera.location = centre + Vector((0, -0.45, 0))
    label.hide_render = True
    hand_tile = render(out / f"rig_{name}_hand_l.png")
    return np.concatenate([hand_tile, body_tile], axis=0)  # Blender pixels start bottom-left


def save_sheet(tiles, path):
    while len(tiles) % COLUMNS:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.concatenate(tiles[i:i + COLUMNS], axis=1) for i in range(0, len(tiles), COLUMNS)]
    sheet = np.concatenate(rows[::-1], axis=0)
    image = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], alpha=False)
    image.pixels.foreach_set(sheet.ravel())
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()


# ---- main -------------------------------------------------------------------------------------

def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    spec = cv.require_spec(arg(argv, "--id"))
    out = Path(arg(argv, "--out")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    twist = arg(argv, "--twist-share")
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = bpy.data.objects["Body"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
    garments = [bpy.data.objects[n] for n in ("Top", "Bottom") if n in bpy.data.objects]
    bone_names = [b.name for b in rig.data.bones if b.use_deform]
    report = {"id": spec["id"], "source": "live, twist share " + twist if twist else "MO-RIG-TEST",
              "humanoid": check_humanoid(spec, rig)}

    # Measure without masks or subdivision, so vertex order matches the base mesh.
    switched = [(m, m.show_viewport) for o in meshes for m in o.modifiers if m.type != "ARMATURE"]
    for m, _ in switched:
        m.show_viewport = False
    face_keys = set(cv.ARKIT_52) | set(cv.VISEMES_15)
    for key in [o.data.shape_keys for o in meshes if o.data.shape_keys]:
        if key.animation_data:
            key.animation_data.action = None  # MO-VIS-TEST must not move the face during the poses
        for block in key.key_blocks:
            if block.name in face_keys:  # MPFB body-shape keys stay on: the rig is fitted to them
                block.value = 0.0
    rig_poses.reset(rig)
    rest, _ = evaluated(body)
    assert len(rest) == len(body.data.vertices)
    skin = skin_mask(body)
    weights = {o.name: weight_matrix(o, bone_names) for o in meshes}
    report["weights"] = check_weights(rig, meshes, body, bone_names, weights, rest, skin)

    topo = topology(body.data)
    rest_faces = face_vectors(rest, topo[1])
    first = np.array([f[0] for f in topo[1]])
    dominant = weights[body.name][first].argmax(axis=1)
    regions = Regions(rig, rest, skin, weights[body.name], bone_names, shown_by_masks(body))
    cloth = [GarmentRegions(rig, g, bone_names) for g in garments]  # at rest, before render subdivision
    hidden_group = body.vertex_groups["Delete.outfit"].index
    hidden = [v.index for v in body.data.vertices if skin[v.index]
              and any(g.group == hidden_group and g.weight > 0.5 for g in v.groups)]
    footprint = garment_footprint(body, outfit_garments(spec))
    opening = set(np.flatnonzero(skin)) - footprint  # neck, arms, legs: skin meant to show
    hem = set(opening)
    neighbours = vertex_neighbours(body.data)
    for _ in range(HEM_RINGS):  # the rings of skin next to an opening show at the hem by design
        hem |= {j for i in hem for j in neighbours[i]}
    unmasked = footprint - set(hidden)
    watched = (sorted(unmasked - hem), sorted(unmasked & hem))
    report["unmasked_skin_in_outfit_footprint"] = {"away_from_hems": len(watched[0]), "hem_band": len(watched[1])}

    frames = rig_poses.pose_frames()
    action = bpy.data.actions.get("MO-RIG-TEST")
    if not twist:
        if action is None:
            sys.exit("MO-RIG-TEST not in the file; run build_avatar.py --only rig first")
        frames = {m.name: m.frame for m in action.pose_markers}
        rig.animation_data_create()
        rig.animation_data.action = action
        if hasattr(rig.animation_data, "action_slot") and action.slots:
            rig.animation_data.action_slot = action.slots[0]
    scene = bpy.context.scene

    def pose(name):
        if twist:
            rig_poses.apply(rig, rig_poses.POSES[name], float(twist))
        else:
            scene.frame_set(frames[name])

    report["poses"] = {}
    with render_subdivision(garments):  # the cloth as it renders; the body has no subdivision
        for name in frames:
            pose(name)
            report["poses"][name] = measure_pose(rig, body, regions, topo, rest, rest_faces, dominant,
                                                 bone_names, hidden, watched, garments, cloth)
            if name == "pinch":
                tip = (rig.pose.bones["thumb_03_l"].tail - rig.pose.bones["index_03_l"].tail).length
                report["poses"][name]["pinch_bone_gap_mm"] = round(tip * 1000, 1)
    for m, shown in switched:
        m.show_viewport = shown
    base = report["poses"]["a_pose"]["garment_holes"]["exposed_covered_vertices"]  # rest pose
    for rows in report["poses"].values():
        holes = rows["garment_holes"]
        holes["more_than_rest"] = holes["exposed_covered_vertices"] - base
        holes["flags"] = ["garment-hole"] if holes["exposed_covered_vertices"] > HOLE_MAX else []

    rendering = "--no-render" not in argv
    if rendering:
        camera, label = stage()
    if rendering and "--no-audit" not in argv:
        label.hide_render = True
        (out / "audit").mkdir(exist_ok=True)
        with audit_render():
            for name in frames:
                pose(name)
                report["poses"][name]["see_through"] = audit_pose(body, out / "audit", name, camera)
    flagged = {n: sorted({f"{r}:{f}" for r, row in p.items() if isinstance(row, dict) for f in row.get("flags", [])})
               for n, p in report["poses"].items()}
    report["flagged"] = {n: f for n, f in flagged.items() if f}
    report["flag_count"] = sum(len(f) for f in flagged.values())
    worse = None
    if arg(argv, "--baseline"):
        baseline = json.loads(Path(arg(argv, "--baseline")).read_text(encoding="utf-8"))
        worse = worse_than(baseline["poses"], report["poses"])
        report["worse_than_baseline"] = worse
    (out / "rig_check.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("HUMANOID", json.dumps(report["humanoid"]))
    print("WEIGHTS", json.dumps(report["weights"]))
    for name, rows in report["poses"].items():
        print("POSE", name, json.dumps(rows))
    print("FLAGGED", report["flag_count"], json.dumps(report["flagged"]))

    if rendering:
        tiles = []
        for name in frames:
            pose(name)
            tiles.append(render_pose(rig, out, name, camera, label, [f.split(":")[1] for f in flagged[name]][:2]))
        save_sheet(tiles, out / "rig_sheet.png")
        print("SHEET", out / "rig_sheet.png")
    if worse is not None:
        print("WORSE", len(worse))
        for line in worse:
            print("  ", line)
        if worse:
            sys.exit(1)


main()
