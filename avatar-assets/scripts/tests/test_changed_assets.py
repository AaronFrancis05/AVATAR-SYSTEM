"""B2: CI rebuilds only the assets a change touches."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import changed_assets as ca  # noqa: E402

AVATARS = ["AV-01", "AV-02"]


def test_a_spec_touches_only_its_avatar():
    r = ca.classify(["avatar-assets/specs/AV-02.yaml"], AVATARS)
    assert r["avatars"] == ["AV-02"] and r["scenes"] == []


def test_the_build_chain_touches_every_avatar():
    for f in ("avatar-assets/scripts/blender/avatars/hair.py", "avatar-assets/scripts/blender/lib/conventions.py",
              "avatar-assets/scripts/blender/export/export_web.py", "avatar-assets/specs/correctives.yaml",
              "tools/blender/addons.lock.json", ".github/workflows/assets.yml"):
        assert ca.classify([f], AVATARS)["avatars"] == AVATARS, f


def test_a_scene_brings_the_avatar_it_is_checked_on():
    r = ca.classify(["avatar-assets/scripts/blender/scenes/build_scene_SC04.py"], AVATARS)
    assert r == {"avatars": ["AV-01"], "scenes": ["SC-04"],
                 "reasons": {"AV-01": ["needed by SC-04"], "SC-04": ["avatar-assets/scripts/blender/scenes/build_scene_SC04.py"]}}


def test_other_changes_touch_nothing():
    files = ["apps/web/src/app/page.tsx", "PLAN.md", "avatar-assets/scripts/blender/scenes/build_scene_SC02.py",
             "avatar-assets/specs/AV-09.yaml", "avatar-assets/scripts/blender/motion/make_idle.py",
             "avatar-assets/scripts/blender/avatars/build_smplx_template.py", ""]
    assert ca.classify(files, AVATARS) == {"avatars": [], "scenes": [], "reasons": {}}


def test_windows_paths_count_the_same():
    assert ca.classify([r"avatar-assets\specs\AV-01.yaml"], AVATARS)["avatars"] == ["AV-01"]


def test_the_spec_folder_lists_the_avatars():
    assert set(AVATARS) <= set(ca.all_avatars())
