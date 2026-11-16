# Plan

Live progress for the build. The full agreed plan, with every change from the source documents, is in [docs/build-plan.md](docs/build-plan.md). Requirement status is in [docs/requirements-trace.md](docs/requirements-trace.md).

**Now:** foundation. **Next gate:** P1.

## Step 0: AWS setup

- [x] `avatar-system` profile signed in and account checked
- [x] Agent Toolkit skills listed, `aws-mcp` profile list updated
- [x] AWS rules added to `CLAUDE.md`
- [x] GPU path checked: `g6.xlarge` offered, dry run passes, quota 0
- [x] Budget alarms at $25, $50, $75
- [x] 8 vCPU G quota requested
- [ ] Quota approved
- [ ] Session restarted so `aws-mcp` connects

## Foundation

- [x] Repo folders, ADRs, feasibility template, records
- [x] S1 conventions, S2 asset QA, S3 web export (tested on a cube, Blender 5.1.2 and 5.2.3)
- [x] Local client for the Blender MCP add-on
- [x] First local commit
- [x] Private GitHub repo and first push
- [ ] CDK stack: S3, KMS, SQS, IAM role, GPU launch template, nightly stop
- [x] Modal GPU for Blender checks (`infra/modal/blender_app.py`, L40S, Blender 5.1.2 with VRM and MPFB): A8 rig check on AV-01 in 121 s against 714 s on the laptop (231 s with start-up and transfer); all 1,565 values in `rig_check.json` identical, close-ups match by eye
- [x] Modal moved to workspace `aarontaremwa8` (2026-11-15): rig check on AV-01 in 105.6 s, all 1,480 shared values equal to the last `voxsign3` run, 32 flags on both
- [ ] A9 export, part 1 done (2026-11-15): `export_web.py` prepares avatars in memory (8,365 masked Body vertices deleted, 23 fixed shape keys folded into the base shape, rig at rest, no animation), checks every exported mesh's triangle count, and stops the optimiser merging or simplifying; trial LOD0 has 42,286 triangles, 97 Body keys, 0 validator errors, 27.6 MB of which 26.3 MB is PNG textures; `.vrm` 57.8 MB uncompressed; without morph normals the `.glb` is 0.4 MB smaller; part 2 (2026-11-15): avatar textures are cut to the LOD's size and stored as WebP (ktx is not installed), which takes LOD0 from 27.6 MB to 3.23 MB (images 26.3 to 1.98 MB), still 42,286 triangles, 97 keys, 55 bones, 0 validator errors; the `.vrm` carries both twist roll constraints (Y axis, weight 0.5, source the hand) but is 57.8 MB because nothing compresses it; the WebP textures are not yet looked at in a render; part 3 (2026-11-16): LOD1 and LOD2 are made in memory at export, each decimated from the one before with edit-mode decimate, which keeps shape keys and bone weights (`conventions.LOD_KEEP`; the Body's face and hands are whole at LOD1 and thinned at LOD2, since they alone are 12,766 triangles); LOD1 23,361 of 25,000 triangles, 1.47 MB of 12, 93 of 95 Body keys within 5% of their LOD0 reach; LOD2 9,765 of 10,000, 0.84 MB of 4, 76 of 95 keys within 5%; every LOD has 97 keys, 55 bones, 0 validator errors and its own `.vrm` (57.8, 30.6 and 13.9 MB, uncompressed); not looked at in a render or the player yet; the 19 LOD2 keys that lose reach are all pose correctives (15 knuckle keys at 51 to 95%, elbow bend 68%, shoulder forward 83%), no face shape or viseme, so LOD2 is not for signing; part 4 (2026-11-16): the export writes `<ID>.rig.json` (7.8 kB) from `correctives.player_rules()`: the 52-bone humanoid map, 30 corrective rules (key, bone, swing reading, sign, start, full) and the 2 twist rules, every key and bone in it checked present in the LOD0 `.glb`, so the player uses the small `.glb` with this file and the `.vrm` is kept for VRM tools; open: whether the LOD2 loss shows, a compressed VRM, `rig.json` for the player, QA budgets read from the exported file
- [x] Forearm twist bones (2026-11-15): `lowerarm_twist_01_l/r` from `specs/correctives.yaml` `twist_bones`, 55 bones, each takes half the hand's roll through a Copy Rotation constraint the VRM add-on exports as a roll constraint; forearm weights move to the twist bone along the bone (904 vertices); test poses put all roll on the hand; master rebuilt (backup `.20261115-235216.bak`) and checked on Modal: wrist girth 0.82 to 0.86 at 91 degrees (0.71 to 0.76 without), elbows 0.87 (0.82), 32 flagged regions as before with no new flag, proof 0 red pixels against a control of 150,851, see-through in hand_at_face 16 to 18 px (accepted by Aaron); open: the VRM export of the constraint is untested, and the player must apply it
- [ ] Modal job for 2D lip-sync (MuseTalk); waits on Aaron's video (consent for his own footage on Modal given 2026-11-13)

## Prototype 1 (Days 1-2)

- [x] Blender 5.1.2 for hands-on work (Aaron)
- [x] Install MPFB 2.0.18, VRM 4.10.4 and face packs in Blender 5.1.2 (pinned in `tools/blender/addons.lock.json`)
- [x] Install CC0 packs: system assets, `shirts01`, `pants01`
- [x] Agent worker: LLM stage with `LLM_CHAIN`; 16 tests pass; Groq and Gemini called live, failover works both ways
- [x] Agent worker: voice conversation over LiveKit with per-stage latency, on LiveKit Inference; working, 14 of 15 turns replied
- [x] `tools/gatebot`: headless client, plays speech, measures reply time, captures transcripts
- [x] Measured from a CPU server in `eu-north-1` (`infra/cpu-test`): Nova, 10 of 10 turns, reply median 1,373 ms, p95 1,663 ms; Flux slower at 1,546 ms. Laptop numbers are not valid
- [ ] Amara: A1 to A9 (A1 to A8 done: `build_avatar.py` and `hair.py`, 1.68 m, 53 bones, braided updo, CC0 t-shirt and trousers, 6 materials, 58,096 tris by QA; 52 ARKit keys from `faceunits01` and 15 visemes from `visemes02` per `specs/visemes.yaml`, carried to teeth, tongue, eyes, brows and lashes, checked by `face_sheet.py`, test action MO-VIS-TEST; A8: 52-bone VRM 1.0 humanoid map in `specs/AV-01.yaml`, matches the VRM add-on's auto map, 0 validator errors; 4 bone influences per vertex; outfit mask rebuilt from the garments' .mhclo binding, garments skinned to the body; 12-pose MO-RIG-TEST by `rig_poses.py`, checked by `rig_check.py`: hands and wrists clean, no candy-wrapper, no skin through the shirt at rest or in the hand poses, one 2 mm skin dot at the back shoulder with arms overhead; crossed_arms rebuilt unmirrored (left forearm over right, lower palm to the body) and hands_at_chest moved off the chest; rig_check now flags arm-through-arm and forearm-through-cloth (0 in all poses), measures joints on visible skin only and the shirt around shoulders and elbows, and its hole test casts from the skin point (cloth under 1 mm above read as a hole); body joint weights smoothed from stored MPFB weights (`specs/correctives.yaml`, rerun gives the same file); 12 pose correctives by `correctives.py` (elbow bend, shoulder raise, shoulder forward, both sides, Body and Top), driven by joint swing; 32 flags left over the 12 poses, none seen in close renders of neck, sleeves, armpits and back: shirt shoulders (6), fingers in fist/pinch/point/thumbs_up (4), deep-bend elbows (3), poke-through 1-20 vertices (11) and holes 1-6 vertices (8) at the sleeve and collar openings; tried and dropped: elbow hinge roll, separate shirt smoothing (skin through the sleeve), shirt offset, posed poke masking (cut holes at neck and sleeves); next: elbow crease-bulge and finger knuckle correctives, then the openings; B4 player must drive the corrective morphs (rule in the spec); long-wavy variant has no outfit, so A8 runs on the master only; nape fixed: cornrows run to the hairline and end on the skin, scalp cap edge smooth and flush; flag clean-up stage 0 done: trial builds with `build_avatar.py --save-as`, `rig_check.py --baseline` lists measures that got worse, and a see-through render audit (back faces, mask on against mask off, 8 views per pose) that reads 16 px on the master from a 1-2 mm gap at the shirt hem on both hips (7 px in crossed_arms) and about 2,000 px on a deliberately bad mask; the shirt measure now includes the shirt's corrective keys and the 6 shirt-shoulder regions are still flagged; baseline is 32 flagged regions plus see-through in 12 poses; hip gap to be fixed with the sleeve and collar openings; stage 1 done: joint and cloth measures skip faces no camera can see (rays from each face against the body and outfit, and only faces whose neighbours are all hidden), proven by `rig_check.py --prove-hidden` with 0 red pixels over 130 close views and a control of 145,777; it skips 271 to 439 finger faces in fist, point and thumbs_up and 8 elbow faces in hand_at_face, and clears no flag, so all 32 flagged regions are on faces that show; stage 2 part 1 done: the elbow key now slides the skin along the smoothed shape (springs on edges and quad diagonals, no move that flips or squashes a face), which clears the hand_at_face elbow and leaves one fold flag (2 faces, limit 1) on each hands_at_chest elbow; 31 flagged regions, nothing worse than the baseline, audit unchanged at 16 px, proof 0 red pixels, two rebuilds identical; tried and dropped: a 110 degree elbow key, a wider elbow region, sliding the shirt on its own and binding the shirt to the skin (both raised poke-through), so the 6 shirt-shoulder regions are still open; stage 4 part 1 done: 12 knuckle keys per hand (`knuckle` in `specs/correctives.yaml`, one per finger joint, sculpted at the fist angle, driven by the joint's whole swing) clear stretch and collapse on the fingers in fist, point and thumbs_up; fold stays flagged there and is up 0.5 to 0.7 points in fist and thumbs_up, accepted by Aaron on 2026-11-13; pinch keeps its stretch flag (its joints bend less than the keys' start); Body now has 30 correctives and the correctives build takes about 10 minutes; open on elbows and fingers: a few crease-bottom faces are folded with the correction and squashed without it, which sliding cannot fix; B4 must drive the 24 knuckle keys from the swing angle (rule in the spec header); stage 3 part 1 done: `fit_under_outfit` in `build_avatar.py` (last in the rig step, or `--only fit`) poses the 12 tests, unmasks hidden skin the cloth stops covering (25 vertices) and moves visible skin under the outfit inward where it comes through or sits within 1.5 mm of the cloth (760 vertices, at most 5.3 mm, always-on key `fit_under_outfit`); garment holes are 0 in all poses and poke-through 0 in 11, leaving 3 bare vertices in crossed_arms that the sleeve slides past; 13 flagged regions; the see-through audit is up one pixel in t_pose (16 to 17, down the sleeve), accepted by Aaron for now with a zero target at the end of stage 3; the hip hem gap is still open; trial checks and build steps now run on Modal (`blender_app.py::check --blend`, `::build`); master rebuilt with the full rig step on Modal on 2026-11-13 (438 s; 30 body correctives, fit key, backup `.20261113-153954.bak`), checked there: 13 flagged regions, proof 0 red pixels; shirt shoulders (6 regions) recorded as known on 2026-11-13: in arms_up and wave the cloth over the open armpit stretches to 3.8 times rest (32 of 94 faces in arms_up), sliding the shirt only halves it (22.5% to about 10%, limit 1%), so it waits for the Prototype 2 cloth bake; crossed_arms and hand_at_face are 1 to 2 crease faces by the collar, the same fold question as elbows and fingers; see-through recorded as known on 2026-11-13: the audit's 16 px (7 in crossed_arms) are a 1 to 2 mm strip of masked skin between the shirt hem and the trouser waistband on each hip, seen only from about 45 degrees above, and 1 px is masked skin up the sleeve in t_pose; three trials that unmask skin a camera can see past the cloth (any direction, camera directions only, rest pose only) each cleared the hips but also unmasked skin under the sleeves, which added 3 flagged shoulder-skin regions and put 3 to 651 red pixels in the hidden-face proof, so the change was dropped; a version limited to skin under the trousers is untried; for A9: `export_web.py` uses `export_apply=True`, which does not apply Mask modifiers on meshes with shape keys, so hidden skin may ship; A9 LODs and export next)
- [ ] Scenes C1, C7, C8, C2; motion M1, M5
- [ ] Web player (B4) and demo page
- [ ] 2D lip-sync with Aaron's video (needs GPU, video, consent note)
- [ ] **Gate P1:** 50 conversations, median reply under 1.5 s, 30 fps on a low-end phone, cost per minute

## Prototype 2 (Days 3-4)

- [ ] Supabase schema with row-level security, REST API, client tokens, webhooks
- [ ] Luganda and Swahili voices, code-switching, captions, listening behaviour
- [ ] Consent page, dashboard v0, playground, RAG and tools, metering
- [ ] Daniel, SC-02, SC-03, M2, M4
- [ ] Batch video with C2PA, cloth bake, spring bones, five gestures
- [ ] SC-04, sign preview on sample data, widget, web SDK, LiveKit plugin, asset QA in CI
- [ ] **Gate P2:** create persona, talk live, render a video, preview a sign clip

## Production v1.0 (Day 5)

- [ ] Moderation, AI disclosure, audit log, revocation, abuse form
- [ ] Metering, free-tier limits, test-mode credits, usage page
- [ ] Sign review console, asset library, operator screen, thumbnails, 2D-to-3D fallback
- [ ] Public pages, status page, API docs, runbook, retention jobs, recording
- [ ] Deploy to Vercel, Supabase, AWS and LiveKit
- [ ] **Gate v1.0:** deployed, smoke tests pass, budget alarms confirmed

## Waiting on Aaron

- Session restart
