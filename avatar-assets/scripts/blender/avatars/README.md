# avatars

MPFB base, outfit, face shapes, LODs.

- `build_avatar.py`: A2 to A7, body, rig, face assets, hair, outfit, the 52 ARKit face keys and
  the 15 visemes from `specs/AV-NN.yaml` and `specs/visemes.yaml`. `--only face` or
  `--only visemes` reruns one step on an open file.
- `hair.py`: scripted braided updo and long wavy variants, no outside hair asset.
- `face_sheet.py`: A6 and A7 check, labelled contact sheet of every shape at 1.0, with the
  mirror, head-only and lips-against-teeth tests. Nothing is saved.
- `pose_test.py`: A5 check, four poses rendered to a sheet.
- `render_light_test.py`: skin tone check under 5600 K light.
