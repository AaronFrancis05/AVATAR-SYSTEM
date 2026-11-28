"""M6: preview a recorded sign clip on the SC-04 signing backdrop, for review.

    blender assets/avatars/SMPLX_template/SMPLX_template.blend --background \
        --python scripts/blender/scenes/sign_preview_SC04.py -- \
        --motion assets/motion/sign/<file>.npz --out renders/sign/<file> [--aspects 16x9,9x16,1x1]
        [--samples 16] [--scale 50] [--no-render] [--stills 1,40]

Plays the motion with preview_sign_motion.py's loader and keyer (root orientation and translation
off, so the signer faces the camera and stays framed), builds SC-04 around it with
build_scene_SC04's backdrop, lights and camera framing, and renders <out>_<aspect>.mp4.

The cameras are framed from this clip's own hands: every hand and finger vertex over every frame,
plus waist to just above the head, so no frame of the sign can put a hand outside the picture. Then
the M6 check projects those vertices through each camera for every frame and reports the frames
where any hand comes closer than build_scene_SC04.PASS_MARGIN to an edge (it must be none), and the
SMPL-X joints the template has no bone for. Writes <out>.json.

Sign motion only comes from recorded files in assets/motion/sign/; this script never makes or
changes a sign. SMPL-X renders are internal review previews only (non-commercial licence).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))            # preview_sign_motion
sys.path.insert(0, str(HERE.parent))                # build_scene_SC04
import build_scene_SC04 as sc  # noqa: E402
import preview_sign_motion as psm  # noqa: E402

HAND_WORDS = ("wrist", "index", "middle", "ring", "pinky", "thumb")
HEADROOM = 0.06  # metres above the top of the head (the mesh top, not a joint)


def hand_vertices(body, arm):
    bones = {g.index: g.name for g in body.vertex_groups if g.name in arm.pose.bones}
    hands = {i for i, n in bones.items() if any(w in n for w in HAND_WORDS)}
    chosen = []
    for v in body.data.vertices:
        deform = [g for g in v.groups if g.group in bones]
        if deform:
            best = max(deform, key=lambda g: g.weight)
            if best.group in hands and best.weight > 0.5:
                chosen.append(v.index)
    return np.array(chosen)


def world_coords(body):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(deps)
    mesh = ev.to_mesh()
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    mw = np.array(body.matrix_world)
    return co @ mw[:3, :3].T + mw[:3, 3]


def project(points, cam, size):
    """Normalised frame coordinates (u right, v up) of world points for a level camera looking
    along +Y with sensor fit AUTO, the cameras build_scene_SC04.frame_camera makes."""
    w, h = size
    rel = points - np.array(cam.location)
    depth = rel[:, 1]
    span_w = cam.data.sensor_width / cam.data.lens * (1 if w >= h else w / h)
    span_h = cam.data.sensor_width / cam.data.lens * (1 if h >= w else h / w)
    return 0.5 + rel[:, 0] / depth / span_w, 0.5 + rel[:, 2] / depth / span_h


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--motion", required=True)
    p.add_argument("--out", required=True, help="path prefix: <out>_<aspect>.mp4 and <out>.json")
    p.add_argument("--aspects", default="16x9,9x16,1x1")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--scale", type=int, default=50, help="render size, percent of the SC-04 sizes")
    p.add_argument("--no-render", action="store_true")
    p.add_argument("--stills", default="", help="comma-separated frames to render as PNG instead of the video")
    a = p.parse_args(argv)
    started = time.time()
    scene = bpy.context.scene
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    motion = psm.load_motion(a.motion)
    arm = psm.find_smplx_armature()
    skipped = [j for j in psm.JOINTS if psm.bone_for(arm, j) is None]
    n = psm.apply_motion(arm, motion, use_root=False, use_trans=False)
    body = next(c for c in arm.children if c.type == "MESH")
    hands = hand_vertices(body, arm)

    # Hand vertices over every frame; head top and waist at rest.
    scene.frame_set(1)
    rest = world_coords(body)
    per_frame = []
    for f in range(1, n + 1):
        scene.frame_set(f)
        per_frame.append(world_coords(body)[hands])
    all_hands = np.concatenate(per_frame)
    pelvis = arm.matrix_world @ arm.pose.bones["pelvis"].head
    shoulders = [arm.matrix_world @ arm.pose.bones[f"{s}_shoulder"].head for s in ("left", "right")]
    lo = Vector((min(all_hands[:, 0].min(), min(s.x for s in shoulders) - 0.12), 0.0,
                 min(all_hands[:, 2].min(), pelvis.z)))
    hi = Vector((max(all_hands[:, 0].max(), max(s.x for s in shoulders) + 0.12), 0.0,
                 max(all_hands[:, 2].max(), rest[:, 2].max() + HEADROOM)))
    nearest_y = float(all_hands[:, 1].min())

    for obj in [o for o in bpy.data.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj)
    aspects = a.aspects.split(",")
    cameras = {k: sc.frame_camera(f"CAM_sign_{k}", sc.ASPECTS[k], lo, hi, nearest_y) for k in aspects}
    sc.backdrop(arm.matrix_world.translation.y)
    sc.light_rig(Vector(((lo.x + hi.x) / 2, arm.matrix_world.translation.y, (lo.z + hi.z) / 2)))
    sc.render_settings(a.samples)
    # render_settings sets the platform's 30 fps; a sign must play at its recorded rate, or it reads
    # 25% fast at 24 fps (first previews, 2026-11-28).
    scene.render.fps, scene.render.fps_base = max(1, round(motion["fps"])), 1.0

    # The M6 check, every frame and camera; the projection is checked against Blender's own once.
    check = {}
    for k, cam in cameras.items():
        scene.render.resolution_x, scene.render.resolution_y = sc.ASPECTS[k]
        probe = Vector(all_hands[0])
        ref = world_to_camera_view(scene, cam, probe)
        u0, v0 = project(all_hands[:1], cam, sc.ASPECTS[k])
        if abs(ref.x - u0[0]) > 1e-4 or abs(ref.y - v0[0]) > 1e-4:
            sys.exit(f"projection mismatch on {k}: blender {ref.x:.4f},{ref.y:.4f} ours {u0[0]:.4f},{v0[0]:.4f}")
        margins = []
        for pts in per_frame:
            u, v = project(pts, cam, sc.ASPECTS[k])
            margins.append(float(min(u.min(), v.min(), 1 - u.max(), 1 - v.max())))
        margins = np.array(margins)
        check[k] = {"min_edge_margin": round(float(margins.min()), 3),
                    "frames_below_margin": int((margins < sc.PASS_MARGIN).sum()),
                    "worst_frame": int(margins.argmin()) + 1,
                    "camera": [round(v, 3) for v in cam.location]}
    passed = all(c["frames_below_margin"] == 0 for c in check.values())

    meta = np.load(a.motion, allow_pickle=False)
    report = {"motion": str(Path(a.motion).name), "frames": n, "fps": motion["fps"],
              "seconds": round(n / motion["fps"], 2),
              "source": str(meta["source"]) if "source" in meta.files else None,
              "licence": str(meta["licence"]) if "licence" in meta.files else None,
              "hand_vertices": int(len(hands)), "skipped_joints": skipped,
              "check": check, "pass": passed, "setup_s": round(time.time() - started, 1)}

    if not a.no_render:
        t = time.time()
        report["outputs"] = []
        for k, cam in cameras.items():
            scene.camera = cam
            scene.render.resolution_x, scene.render.resolution_y = sc.ASPECTS[k]
            scene.render.resolution_percentage = a.scale
            if a.stills:
                scene.render.image_settings.file_format = "PNG"
                if hasattr(scene.render.image_settings, "media_type"):
                    scene.render.image_settings.media_type = "IMAGE"
                for f in [int(x) for x in a.stills.split(",")]:
                    scene.frame_set(f)
                    scene.render.filepath = f"{out}_{k}_{f:04d}.png"
                    bpy.ops.render.render(write_still=True)
                    report["outputs"].append(scene.render.filepath)
            else:
                target = psm.set_output(f"{out}_{k}.mp4")
                scene.frame_start, scene.frame_end = 1, n
                bpy.ops.render.render(animation=True)
                report["outputs"].append(target)
                report.setdefault("video_s", {})[k] = round(scene.frame_end / scene.render.fps, 2)
                if abs(report["video_s"][k] - n / motion["fps"]) > 0.05:
                    sys.exit(f"video is {report['video_s'][k]} s; the motion is {n / motion['fps']:.2f} s")
        report["render_s"] = round(time.time() - t, 1)
    report["total_s"] = round(time.time() - started, 1)
    Path(f"{out}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("SIGN_PREVIEW", json.dumps({k: report[k] for k in ("motion", "frames", "pass", "skipped_joints", "check")}),
          flush=True)


if __name__ == "__main__":
    main()
