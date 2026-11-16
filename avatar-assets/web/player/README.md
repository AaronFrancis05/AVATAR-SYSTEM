# player

three.js / React Three Fiber player for the avatars (prompt B4). First part: it shows one avatar
LOD and runs its rig rules; the motion set, lip-sync events and scene are not in yet.

- `src/rig.ts`: the rig maths with no three.js in it: swing and twist of a bone's rotation, the
  weight of a pose-corrective key, the rotation of a twist bone.
- `src/RigDriver.ts`: applies `<ID>.rig.json` to a loaded avatar every frame.
- `src/AvatarPlayer.tsx`: `<AvatarPlayer avatarUrl rigUrl onReady onFrame />`.
- `demo/main.tsx`: a rig test page (forearm roll, elbow bend, finger curl, viseme cycle, LOD and
  view pickers, fps, rules on or off).

The avatar is the `.glb` from `scripts/blender/export/export_web.py` plus the `rig.json` written
beside it. three.js runs no Blender drivers and a `.glb` holds no constraints, so the player works
the corrective weights and twist rotations out itself.

    pnpm install                      # at the repo root
    pnpm --filter @avatar/player test
    pnpm --filter @avatar/player dev  # http://localhost:5173, reads AV-01's export folder

`test/fixtures/AV-01.rig-fixture.json` holds Blender's own driver values for the 12 test poses.
Rewrite it after any change to `specs/correctives.yaml` or the rig:

    blender AV-01_Amara.blend --background --python scripts/blender/avatars/rig_fixture.py -- --id AV-01
