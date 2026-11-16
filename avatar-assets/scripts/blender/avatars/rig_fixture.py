"""B4: what Blender's drivers give in the 12 test poses, as a fixture for the web player's tests.

    blender AV-01_Amara.blend --background --python rig_fixture.py -- --id AV-01

three.js runs no drivers, so the player works the corrective weights and twist-bone rotations out
itself from rig.json. This writes, for every pose of rig_poses.POSES, each rule bone's rotation
from rest (bone space, x y z w) and the weight Blender's driver gives each corrective key, to
web/player/test/fixtures/<ID>.rig-fixture.json. The player's tests must reproduce the weights
from the rotations.
"""
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventions as cv  # noqa: E402
import correctives  # noqa: E402
import rig_poses  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    spec = cv.require_spec(argv[argv.index("--id") + 1])
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = bpy.data.objects["Body"]
    if rig.animation_data:
        rig.animation_data.action = None
    rules = correctives.player_rules()
    bones = sorted({r["bone"] for r in rules["correctives"]} | {t["source"] for t in rules["twist_bones"]})
    poses = {}
    for name, pose in rig_poses.POSES.items():
        rig_poses.apply(rig, pose)
        graph = bpy.context.evaluated_depsgraph_get()
        graph.update()
        keys = body.evaluated_get(graph).data.shape_keys.key_blocks
        rotations = {}
        for bone in bones:
            q = rig.pose.bones[bone].matrix_basis.to_quaternion()
            rotations[bone] = [round(v, 7) for v in (q.x, q.y, q.z, q.w)]
        poses[name] = {"rotations": rotations,
                       "weights": {r["key"]: round(keys[r["key"]].value, 5) for r in rules["correctives"]}}
    rig_poses.reset(rig)
    out = cv.repo_root() / "web" / "player" / "test" / "fixtures" / f"{spec['id']}.rig-fixture.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"id": spec["id"], "rules": rules, "poses": poses}, indent=1), encoding="utf-8")
    live = sum(1 for p in poses.values() for w in p["weights"].values() if w > 0)
    print(f"FIXTURE {out}: {len(poses)} poses, {len(bones)} bones, {live} non-zero weights")


if __name__ == "__main__":
    main()
