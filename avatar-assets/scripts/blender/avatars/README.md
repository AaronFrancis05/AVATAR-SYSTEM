# avatars

MPFB base, outfit, face shapes, LODs.

- `build_avatar.py`: A2 to A7, body, rig, face assets, hair, outfit, the 52 ARKit face keys and
  the 15 visemes from `specs/AV-NN.yaml` and `specs/visemes.yaml`. `--only face` or
  `--only visemes` reruns one step on an open file.
- `hair.py`: scripted braided updo and long wavy variants, no outside hair asset.
  `build_avatar.py --only hair` rebuilds it on an existing file.
- `face_sheet.py`: A6 and A7 check, labelled contact sheet of every shape at 1.0, with the
  mirror, head-only and lips-against-teeth tests. Nothing is saved.
- `rig_poses.py`: the 12 A8 test poses, built from world directions (no dependence on bone roll).
  `build_avatar.py --only rig` writes the spec's `rig.humanoid_map` into the VRM add-on, gives
  the garments the body's skin weights so cloth and skin move together, keeps the 4 strongest
  bone weights per vertex (what web skinning reads) and keys the poses as the action
  MO-RIG-TEST (one pose every 10 frames, a marker per pose).
- `build_avatar.py --only mask` redoes the body mask under the outfit: the skin the garments'
  .mhclo binding covers, where cloth is over it or it already comes through the cloth, less 4
  rings next to each opening. Measured on the shaped body (MPFB keeps the body shape in shape
  keys) against the cloth at render subdivision.
- `rig_check.py`: A8 check. Humanoid map against the rig, the add-on validator and its automatic
  mapping; skin weights (unweighted, over 4 influences, stray, joint blending); per pose, edge
  stretch, face collapse, folds, wrist and elbow girth with twist (candy-wrapper), skin poking
  through the outfit and masked skin left uncovered; writes `rig_check.json` and a contact sheet.
  Nothing is saved.
- `pose_test.py`: A5 check, four poses rendered to a sheet.
- `render_light_test.py`: skin tone check under 5600 K light.
