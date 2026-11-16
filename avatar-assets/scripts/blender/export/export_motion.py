"""Export a motion set to a motion-only GLB for the web player (development plan, Formats).

    blender AV-01_Amara.blend --background --python scripts/blender/export/export_motion.py -- --id AV-01 --set idle

Loads the actions of assets/motion/master/<set>.blend into the open avatar file (for its rig) and
writes <set>.motion.glb beside the avatar's export: the rig's bones and one glTF animation per
action, no mesh. The player plays them on any LOD of the avatar, whose bones have the same names.

Only bone tracks are written. Shape-key keys in an action (MO-IDLE blinks) need a mesh to target,
and blinks belong to the player's live blink layer, which also blinks on top of gestures. The
avatar file is never saved from here.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
import conventions as cv  # noqa: E402
from check_asset import action_curves, read_glb_json  # noqa: E402
from export_web import asset_folder, optimise, validate  # noqa: E402


def load_actions(path):
    """Append every action in a master motion file; stops if one already exists by that name."""
    with bpy.data.libraries.load(str(path)) as (source, target):
        names = sorted(str(n) for n in source.actions)
        clash = [n for n in names if n in bpy.data.actions]
        if clash:
            sys.exit(f"{path.name}: actions {clash} are already in the avatar file")
        target.actions = list(names)  # a copy: the load swaps the names in this list for the actions
    return [bpy.data.actions[n] for n in names]


def bone_tracks_only(action, rig):
    """Remove an action's channels that are not on this rig's bones; returns how many went."""
    removed = 0
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                for slot in list(action.slots):
                    bag = strip.channelbag(slot)
                    if bag is None:
                        continue
                    if slot.target_id_type != "OBJECT":
                        removed += len(bag.fcurves)
                        strip.channelbags.remove(bag)
        for slot in [s for s in action.slots if s.target_id_type != "OBJECT"]:
            action.slots.remove(slot)
    bones = set(rig.data.bones.keys())
    for curve in list(action_curves(action)):
        if not curve.data_path.startswith('pose.bones["') or curve.data_path.split('"')[1] not in bones:
            raise SystemExit(f"{action.name}: channel {curve.data_path} is not on a bone of {rig.name}")
    return removed


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="the avatar whose rig the clips play on")
    parser.add_argument("--set", required=True, help="motion set: assets/motion/master/<set>.blend")
    args = parser.parse_args(argv)
    spec = cv.require_spec(args.id)
    master = cv.repo_root() / "assets" / "motion" / "master" / f"{args.set}.blend"
    if not master.exists():
        sys.exit(f"no motion set at {master}")
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        sys.exit("no armature in the open file")
    for action in list(bpy.data.actions):  # the avatar's own test actions must not ship
        bpy.data.actions.remove(action)
    actions = load_actions(master)
    report = {"set": args.set, "rig": rig.name, "clips": {}}
    for action in actions:
        dropped = bone_tracks_only(action, rig)
        start, end = action.frame_range
        report["clips"][action.name] = {"frames": [int(start), int(end)], "seconds": round((end - start) / cv.FPS, 3),
                                        "bone_channels": len(action_curves(action)), "shape_key_channels_dropped": dropped}
        track = rig.animation_data.nla_tracks.new() if rig.animation_data else rig.animation_data_create().nla_tracks.new()
        track.name = action.name
        strip = track.strips.new(action.name, int(start), action)
        if hasattr(strip, "action_slot") and action.slots:
            strip.action_slot = action.slots[0]
        track.mute = True
    rig.animation_data.action = None
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    bpy.context.scene.render.fps = cv.FPS
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    out = asset_folder(spec) / "export" / f"{args.set}.motion.glb"
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out), export_format="GLB", use_selection=True, export_yup=True,
        export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
        export_frame_step=1, export_anim_slide_to_zero=True, export_def_bones=False,
        export_skins=False, export_morph=False, export_materials="NONE",
    )
    gltf = read_glb_json(out)
    report["glb_animations"] = {a["name"]: len(a["channels"]) for a in gltf.get("animations", [])}
    report["glb_meshes"] = len(gltf.get("meshes", []))
    report["glb_nodes"] = len(gltf.get("nodes", []))
    report["optimise"] = optimise(out)
    report["mb"] = round(out.stat().st_size / 1e6, 3)
    report["validator"] = validate(out)
    report["file"] = str(out)
    missing = [n for n in report["clips"] if n not in report["glb_animations"]]
    print(json.dumps(report, indent=2))
    if missing or report["glb_meshes"]:
        sys.exit(f"motion file is wrong: clips missing {missing}, meshes {report['glb_meshes']}")


if __name__ == "__main__":
    main()
