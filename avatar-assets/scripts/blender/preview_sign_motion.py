"""
preview_sign_motion.py - play SMPL-X sign-language motion on a rigged avatar in Blender
and render a front-view preview clip for review (for example by Deaf partners, test FT-12).

Run headless, from a .blend that already contains an SMPL-X body added with the
official SMPL-X Blender add-on (add it once from the add-on's sidebar panel, save the file):

    blender template.blend --background --python scripts/blender/preview_sign_motion.py -- \
        --motion data/sentence_001.npz --out renders/sentence_001.mp4

Pipeline check with no motion data (moves the right arm and fingers; it is NOT a real sign):

    blender template.blend --background --python scripts/blender/preview_sign_motion.py -- \
        --demo --out renders/demo.mp4

Motion file: an .npz of SMPL-X parameters, either AMASS style
    poses (N, 165) = 55 joints x axis-angle, plus optional trans (N, 3)
or split style
    root_orient (N, 3), pose_body (N, 63), pose_hand (N, 90), pose_jaw (N, 3), pose_eye (N, 6)
Optional: expression / expressions (N, k), mocap_frame_rate / mocap_framerate / fps.
Models that output 2D or 3D keypoints instead of SMPL-X parameters need a fitting step first.
"""
import argparse
import math
import os
import sys

import numpy as np

try:  # bpy only exists inside Blender; the loader below also works without it
    import bpy
    from mathutils import Quaternion, Vector
except ImportError:
    bpy = None

# Standard SMPL-X joint order (55 joints). Hands: index, middle, pinky, ring, thumb.
_FINGERS = [f"{f}{i}" for f in ("index", "middle", "pinky", "ring", "thumb") for i in (1, 2, 3)]
JOINTS = [
    "pelvis", "left_hip", "right_hip", "spine1", "left_knee", "right_knee", "spine2",
    "left_ankle", "right_ankle", "spine3", "left_foot", "right_foot", "neck",
    "left_collar", "right_collar", "head", "left_shoulder", "right_shoulder",
    "left_elbow", "right_elbow", "left_wrist", "right_wrist", "jaw",
    "left_eye_smplhf", "right_eye_smplhf",
] + [f"left_{f}" for f in _FINGERS] + [f"right_{f}" for f in _FINGERS]
assert len(JOINTS) == 55


def load_motion(path):
    """Return dict: poses (N, 55, 3), trans (N, 3) or None, expr (N, k) or None, fps."""
    d = np.load(path, allow_pickle=True)
    keys = set(d.files)
    if "poses" in keys:
        poses = np.asarray(d["poses"], dtype=np.float64)
        if poses.shape[1] < 165:  # SMPL-H style (156) has no jaw/eyes: insert zeros
            if poses.shape[1] != 156:
                raise ValueError(f"poses has {poses.shape[1]} values per frame; expected 165 or 156")
            n = poses.shape[0]
            poses = np.concatenate([poses[:, :66], np.zeros((n, 9)), poses[:, 66:]], axis=1)
        poses = poses[:, :165]
    elif "pose_body" in keys:
        n = d["pose_body"].shape[0]
        part = lambda k, w: np.asarray(d[k], dtype=np.float64) if k in keys else np.zeros((n, w))
        poses = np.concatenate([part("root_orient", 3), part("pose_body", 63),
                                part("pose_jaw", 3), part("pose_eye", 6),
                                part("pose_hand", 90)], axis=1)
    else:
        raise ValueError(f"no SMPL-X pose arrays found in {path}; keys: {sorted(keys)}")
    fps = 30.0
    for k in ("mocap_frame_rate", "mocap_framerate", "fps"):
        if k in keys:
            fps = float(np.asarray(d[k]).item())
            break
    expr = None
    for k in ("expression", "expressions"):
        if k in keys:
            expr = np.asarray(d[k], dtype=np.float64)
    trans = np.asarray(d["trans"], dtype=np.float64) if "trans" in keys else None
    return {"poses": poses.reshape(-1, 55, 3), "trans": trans, "expr": expr, "fps": fps}


def demo_motion(seconds=4, fps=30):
    """Right arm raises and waves while the fingers curl and open. Pipeline check only."""
    n = int(seconds * fps)
    poses = np.zeros((n, 55, 3))
    t = np.linspace(0, 1, n)
    rs, re, rw = JOINTS.index("right_shoulder"), JOINTS.index("right_elbow"), JOINTS.index("right_wrist")
    lift = np.clip(t * 3, 0, 1)                      # raise over the first third
    poses[:, rs, 2] = 1.2 * lift                     # sign of each axis depends on the rig; it only has to move
    poses[:, re, 1] = 1.4 * lift
    poses[:, rw, 2] = 0.4 * np.sin(t * 2 * math.pi * 3) * lift
    curl = 0.8 * (0.5 - 0.5 * np.cos(t * 2 * math.pi * 2))
    for f in _FINGERS:
        if not f.startswith("thumb"):
            poses[:, JOINTS.index(f"right_{f}"), 2] = curl
    return {"poses": poses, "trans": None, "expr": None, "fps": float(fps)}


def find_smplx_armature():
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE":
            names = {b.name for b in obj.pose.bones}
            if {"pelvis", "right_wrist", "right_index1"} <= names:
                return obj
    raise RuntimeError("No SMPL-X armature in this .blend. Add an SMPL-X body with the "
                       "SMPL-X add-on, save the file, and run again with that file.")


def bone_for(arm, joint):
    pb = arm.pose.bones
    for name in (joint, joint.replace("_smplhf", "")):
        if name in pb:
            return pb[name]
    return None


def apply_motion(arm, motion, use_root, use_trans):
    poses, n = motion["poses"], motion["poses"].shape[0]
    bones = {j: bone_for(arm, j) for j in JOINTS}
    missing = [j for j, b in bones.items() if b is None]
    if missing:
        print(f"[preview] {len(missing)} joints have no matching bone and are skipped: {missing}")
    for b in bones.values():
        if b is not None:
            b.rotation_mode = "QUATERNION"
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, n
    scene.render.fps = max(1, round(motion["fps"]))
    mesh = next((c for c in arm.children if c.type == "MESH"), None)
    keys = mesh.data.shape_keys.key_blocks if mesh and mesh.data.shape_keys else {}
    for f in range(n):
        frame = f + 1
        for j_idx, joint in enumerate(JOINTS):
            b = bones[joint]
            if b is None or (j_idx == 0 and not use_root):
                continue
            rv = Vector(poses[f, j_idx])
            angle = rv.length
            b.rotation_quaternion = Quaternion(rv.normalized(), angle) if angle > 1e-8 else Quaternion()
            b.keyframe_insert("rotation_quaternion", frame=frame)
        if use_trans and motion["trans"] is not None:
            bones["pelvis"].location = Vector(motion["trans"][f])  # frame may need adjusting per rig
            bones["pelvis"].keyframe_insert("location", frame=frame)
        if motion["expr"] is not None:
            for k in range(motion["expr"].shape[1]):
                kb = keys.get(f"Exp{k:03d}") if keys else None
                if kb is not None:
                    kb.value = float(motion["expr"][f, k])
                    kb.keyframe_insert("value", frame=frame)
    return n


def setup_scene(width, height, cam_dist, cam_height, camera=None):
    scene = bpy.context.scene
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):  # name differs across Blender versions
        try:
            scene.render.engine = name
            break
        except TypeError:
            continue
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    # Front camera looking along +Y at the signing space (chest height)
    if camera:  # use a scene preset such as CAM_sign on SC-04 instead of building a camera
        if camera not in bpy.data.objects:
            raise RuntimeError(f"camera '{camera}' is not in this .blend")
        scene.camera = bpy.data.objects[camera]
        return
    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -cam_dist, cam_height)
    cam.rotation_euler = (math.radians(90), 0.0, 0.0)
    scene.camera = cam
    # Soft three-point light
    for name, loc, energy in (("Key", (1.5, -2.5, 2.5), 400), ("Fill", (-2.0, -2.0, 1.8), 150),
                              ("Rim", (0.0, 2.0, 2.5), 200)):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy, ld.size = energy, 2.0
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        scene.collection.objects.link(lo)
        # aim every light at the signer's chest
        lo.rotation_euler = (Vector((0, 0, cam_height)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.color = (0.85, 0.85, 0.85)


def set_output(out_path):
    scene = bpy.context.scene
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    if out_path.lower().endswith(".mp4"):
        try:
            img = scene.render.image_settings
            if hasattr(img, "media_type"):  # Blender 5.x
                img.media_type = "VIDEO"
            img.file_format = "FFMPEG"
            scene.render.ffmpeg.format = "MPEG4"
            scene.render.ffmpeg.codec = "H264"
            scene.render.filepath = os.path.abspath(out_path)
            return out_path
        except (TypeError, AttributeError) as e:
            print(f"[preview] video output not available ({e}); writing PNG frames instead")
    frames_dir = os.path.splitext(os.path.abspath(out_path))[0] + "_frames"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = os.path.join(frames_dir, "frame_")
    return frames_dir


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--motion", help="SMPL-X .npz motion file")
    p.add_argument("--demo", action="store_true", help="use a built-in arm-and-finger test motion")
    p.add_argument("--out", default="renders/preview.mp4", help=".mp4 file, or any other name for PNG frames")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--cam-dist", type=float, default=2.4, help="camera distance in metres")
    p.add_argument("--cam-height", type=float, default=1.25, help="camera height in metres (chest)")
    p.add_argument("--camera", help="existing camera to render from, e.g. CAM_sign (skips the built-in camera and lights)")
    p.add_argument("--use-root", action="store_true", help="apply global body orientation (off: signer faces camera)")
    p.add_argument("--use-trans", action="store_true", help="apply root translation (off: signer stays framed)")
    p.add_argument("--no-render", action="store_true", help="animate and save, but skip rendering")
    p.add_argument("--save", help="save the animated scene to this .blend path")
    a = p.parse_args(argv)
    if not a.motion and not a.demo:
        p.error("give --motion FILE or --demo")
    if bpy is None:
        sys.exit("Run this inside Blender: blender file.blend --background --python preview_sign_motion.py -- ...")

    motion = demo_motion() if a.demo else load_motion(a.motion)
    arm = find_smplx_armature()
    n = apply_motion(arm, motion, a.use_root, a.use_trans)
    setup_scene(a.width, a.height, a.cam_dist, a.cam_height, a.camera)
    target = set_output(a.out)
    print(f"[preview] {n} frames at {bpy.context.scene.render.fps} fps on '{arm.name}'")
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.save))
    if not a.no_render:
        bpy.ops.render.render(animation=True)
        print(f"[preview] rendered to {target}")


if __name__ == "__main__":
    main()
