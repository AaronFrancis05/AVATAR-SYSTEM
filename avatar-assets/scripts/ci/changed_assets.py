"""Which assets a change touches, for asset QA in CI (prompt B2).

    python avatar-assets/scripts/ci/changed_assets.py <base ref> [<head ref>]       # from git
    python avatar-assets/scripts/ci/changed_assets.py --files a.py b.yaml           # given paths

Prints JSON: {"avatars": ["AV-01", ...], "scenes": ["SC-04", ...], "reasons": {...}}. The workflow
rebuilds and checks only those (B2: only assets whose script or spec changed).

Rules, paths from the repo root:
- avatar-assets/specs/AV-xx.yaml                    -> that avatar
- the avatar build chain (avatars/, lib/, export/export_web.py, qa/check_asset.py, the shared
  specs correctives/visemes/phonemes, tools/blender/addons.lock.json, the workflow itself)
                                                    -> every avatar with a spec
- scenes/build_scene_SCxx.py                        -> that scene, plus the avatar it is checked on
Everything else (the web app, renders, docs) touches no asset.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPECS = ROOT / "avatar-assets" / "specs"
BLENDER = "avatar-assets/scripts/blender/"

AVATAR_CHAIN = (
    f"{BLENDER}avatars/",
    f"{BLENDER}lib/",
    f"{BLENDER}export/export_web.py",
    f"{BLENDER}qa/check_asset.py",
    "avatar-assets/specs/correctives.yaml",
    "avatar-assets/specs/visemes.yaml",
    "avatar-assets/specs/phonemes.yaml",
    "avatar-assets/specs/_template.yaml",
    "tools/blender/addons.lock.json",
    "tools/blender/install_addons.py",
    "avatar-assets/scripts/ci/",
    ".github/workflows/assets.yml",
)
# In the avatar folders but not part of any stock avatar's build.
NOT_AVATAR_CHAIN = (f"{BLENDER}avatars/build_smplx_template.py",)
# Scenes CI can build and check, and the avatar each is checked on. SC-02's lesson clip needs voice
# timings and audio made on Windows, so it is not built in CI.
SCENES = {"SC-04": "AV-01"}
SPEC = re.compile(r"^avatar-assets/specs/(AV-\d{2})\.yaml$")
SCENE = re.compile(r"^avatar-assets/scripts/blender/scenes/build_scene_SC(\d{2})\.py$")


def all_avatars(specs: Path = SPECS) -> list[str]:
    return sorted(p.stem for p in specs.glob("AV-*.yaml"))


def classify(files: list[str], avatars: list[str]) -> dict:
    hit: dict[str, list[str]] = {}
    scenes: dict[str, list[str]] = {}
    for raw in files:
        f = raw.replace("\\", "/").strip()
        if not f:
            continue
        if m := SPEC.match(f):
            if m.group(1) in avatars:
                hit.setdefault(m.group(1), []).append(f)
        elif f.startswith(AVATAR_CHAIN) and not f.startswith(NOT_AVATAR_CHAIN):
            for a in avatars:
                hit.setdefault(a, []).append(f)
        elif m := SCENE.match(f):
            scene = f"SC-{m.group(1)}"
            if scene in SCENES:
                scenes.setdefault(scene, []).append(f)
                hit.setdefault(SCENES[scene], []).append(f"needed by {scene}")
    return {"avatars": sorted(hit), "scenes": sorted(scenes),
            "reasons": {k: sorted(set(v)) for k, v in {**hit, **scenes}.items()}}


def git_files(base: str, head: str = "HEAD") -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", f"{base}...{head}"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    return out.splitlines()


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    files = argv[1:] if argv[0] == "--files" else git_files(*argv[:2])
    print(json.dumps(classify(files, all_avatars())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
