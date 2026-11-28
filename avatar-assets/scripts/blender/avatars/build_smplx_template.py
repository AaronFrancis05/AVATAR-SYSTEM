"""The SMPL-X template .blend that preview_sign_motion.py plays sign motion on (prompt M6).

    blender --background --factory-startup --python scripts/blender/avatars/build_smplx_template.py -- \
        --model <SMPLX_NEUTRAL.npz> --out assets/avatars/SMPLX_template/SMPLX_template.blend

Built from the SMPL-X model file itself, in place of the SMPL-X Blender add-on (not installed here):
the neutral template mesh (10,475 vertices), its 55 joints as bones named in SMPL-X order
(preview_sign_motion.JOINTS), the model's linear-blend skin weights and its 10 expression shapes as
shape keys Exp000-Exp009, the names the preview keys.

Every bone points along the armature's +Y with roll 0, so its rest frame is the armature frame. SMPL-X
pose values are axis-angle rotations of each joint relative to its parent in exactly that frame, so
the preview's pose-bone quaternions reproduce the model's forward kinematics. The armature object is
turned +90 degrees about X (SMPL-X is Y-up and faces +Z; Blender is Z-up and the front is -Y) and
lifted so the feet stand on the floor.

Not included: SMPL-X pose correctives (posedirs) and body shape (betas), so elbows and knuckles show
plain linear-blend skinning. That is enough for a review preview; nothing built from this ships.

Licence: SMPL-X is free for non-commercial research only (Aaron's registration). The model file and
the .blend stay out of git (avatars/*/*.blend is ignored); LICENSES.yaml SMPLX-TEMPLATE.
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preview_sign_motion import JOINTS  # noqa: E402

EXPRESSIONS = 10
BONE_LENGTH = 0.03  # metres; the bone's length plays no part in skinning or the pose


def build(model_path: Path) -> bpy.types.Object:
    m = np.load(model_path, allow_pickle=False)
    verts = np.asarray(m["v_template"], dtype=np.float64)
    faces = np.asarray(m["f"], dtype=np.int64)
    joints = np.asarray(m["J_regressor"], dtype=np.float64) @ verts
    parents = np.asarray(m["kintree_table"])[0]
    weights = np.asarray(m["weights"], dtype=np.float64)
    expr = np.asarray(m["shapedirs"], dtype=np.float64)[:, :, 300:300 + EXPRESSIONS]
    if joints.shape[0] != len(JOINTS) or weights.shape != (verts.shape[0], len(JOINTS)):
        sys.exit(f"unexpected model: {joints.shape[0]} joints, weights {weights.shape}")

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)

    arm_data = bpy.data.armatures.new("SMPLX-neutral")
    arm = bpy.data.objects.new("SMPLX-neutral", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    bones = []
    for i, name in enumerate(JOINTS):
        b = arm_data.edit_bones.new(name)
        b.head = joints[i]
        b.tail = joints[i] + np.array([0.0, BONE_LENGTH, 0.0])
        b.roll = 0.0
        bones.append(b)
    for i, p in enumerate(parents):
        if 0 <= p < len(JOINTS) and i != 0:
            bones[i].parent = bones[int(p)]
    bpy.ops.object.mode_set(mode="OBJECT")

    mesh = bpy.data.meshes.new("SMPLX-mesh-neutral")
    mesh.from_pydata(verts.tolist(), [], faces.tolist())
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    body = bpy.data.objects.new("SMPLX-mesh-neutral", mesh)
    bpy.context.scene.collection.objects.link(body)
    body.parent = arm
    for j, name in enumerate(JOINTS):
        group = body.vertex_groups.new(name=name)
        idx = np.nonzero(weights[:, j] > 1e-4)[0]
        for v in idx:
            group.add([int(v)], float(weights[v, j]), "REPLACE")
    mod = body.modifiers.new("Armature", "ARMATURE")
    mod.object = arm

    body.shape_key_add(name="Basis", from_mix=False)
    for k in range(EXPRESSIONS):
        key = body.shape_key_add(name=f"Exp{k:03d}", from_mix=False)
        key.slider_min, key.slider_max = -5.0, 5.0
        key.data.foreach_set("co", (verts + expr[:, :, k]).reshape(-1))

    mat = bpy.data.materials.new("SMPLX_skin")
    mat.diffuse_color = (0.62, 0.45, 0.36, 1.0)
    mat.use_nodes = True
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        sys.exit("no Principled BSDF in the new material")
    bsdf.inputs["Base Color"].default_value = (0.30, 0.16, 0.10, 1.0)  # linear, a mid-brown skin
    bsdf.inputs["Roughness"].default_value = 0.55
    mesh.materials.append(mat)

    arm.rotation_euler = (np.pi / 2, 0.0, 0.0)  # Y-up, facing +Z  ->  Z-up, facing -Y
    arm.location = (0.0, 0.0, -float(verts[:, 1].min()))  # feet on the floor
    return arm


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, help="SMPLX_NEUTRAL.npz (read with allow_pickle=False)")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    arm = build(Path(a.model))
    body = next(c for c in arm.children if c.type == "MESH")
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print(f"SMPLX_TEMPLATE {out} bones={len(arm.pose.bones)} vertices={len(body.data.vertices)} "
          f"groups={len(body.vertex_groups)} keys={len(body.data.shape_keys.key_blocks) - 1}", flush=True)


if __name__ == "__main__":
    main()
