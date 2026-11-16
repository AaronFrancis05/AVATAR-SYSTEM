# player

three.js / React Three Fiber player for the avatars (prompt B4). So far: one avatar LOD, its rig
rules, a looping clip from a motion set, and live blinks; lip-sync events, layers and the scene
are not in yet.

- `src/rig.ts`: the rig maths with no three.js in it: swing and twist of a bone's rotation, the
  weight of a pose-corrective key, the rotation of a twist bone.
- `src/RigDriver.ts`: applies `<ID>.rig.json` to a loaded avatar every frame.
- `src/blink.ts`: the live blink layer (2 to 6 s apart, never even; 2 frames to close, 3 to open).
- `src/AvatarPlayer.tsx`: `<AvatarPlayer avatarUrl rigUrl motionUrl clip blink onReady onFrame />`.
  Each frame the clip poses the bones, `onFrame` adds to them, the rig rules run, then the blink.
- `demo/main.tsx`: a rig test page (idle loop picker, forearm roll, elbow bend, finger curl,
  viseme cycle, blink, LOD and view pickers, fps, rules on or off).

A motion set is a bones-only `.glb` from `scripts/blender/export/export_motion.py`, for example
`idle.motion.glb` with MO-IDLE-01 to 04. Its bone names match every LOD of the avatar. Blinks are
not in the clips: the player blinks live, so it blinks over gestures too.

The avatar is the `.glb` from `scripts/blender/export/export_web.py` plus the `rig.json` written
beside it. three.js runs no Blender drivers and a `.glb` holds no constraints, so the player works
the corrective weights and twist rotations out itself.

    pnpm install                      # at the repo root
    pnpm --filter @avatar/player test
    pnpm --filter @avatar/player dev  # http://localhost:5173, reads AV-01's export folder

`test/fixtures/AV-01.rig-fixture.json` holds Blender's own driver values for the 12 test poses.
Rewrite it after any change to `specs/correctives.yaml` or the rig:

    blender AV-01_Amara.blend --background --python scripts/blender/avatars/rig_fixture.py -- --id AV-01
