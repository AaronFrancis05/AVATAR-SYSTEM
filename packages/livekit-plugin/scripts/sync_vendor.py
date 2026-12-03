"""Copy the viseme rules the plugin ships with from their one source (avatar-assets/).

    python packages/livekit-plugin/scripts/sync_vendor.py

The hosted agent, the Blender clips and this plugin must make the same mouth shapes, so the plugin
carries exact copies; tests/test_plugin.py fails when a copy differs from its source.
"""
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
SOURCES = {
    "lipsync.py": ROOT / "avatar-assets/scripts/blender/lib/lipsync.py",
    "conventions.py": ROOT / "avatar-assets/scripts/blender/lib/conventions.py",
    "phonemes.yaml": ROOT / "avatar-assets/specs/phonemes.yaml",
}
VENDOR = HERE / "src/avatar_system_livekit/_vendor"

if __name__ == "__main__":
    for name, source in SOURCES.items():
        shutil.copyfile(source, VENDOR / name)
        print("copied", source.relative_to(ROOT), "->", (VENDOR / name).relative_to(ROOT))
