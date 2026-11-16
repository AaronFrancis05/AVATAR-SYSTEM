"""Shared conventions for every Blender asset script (prompt S1).

No Blender calls at import time and no third-party packages beyond numpy, so this file
imports the same way inside Blender, in CI and in plain Python tests. Specs are a small
YAML subset (see `_parse_spec`) because Blender's bundled Python has no PyYAML.
"""
import os
import re
import shutil
import time
from pathlib import Path

UNIT_M = 1.0
FORWARD = "-Y"
UP = "Z"
FPS = 30

AVATAR_HEIGHT_RANGE = (1.55, 1.90)
LOD_TRI_BUDGET = {0: 60000, 1: 25000, 2: 15000}  # LOD2 was 10,000: the outfit fell apart (2026-11-16)
TEX_SIZE = {0: 2048, 1: 1024, 2: 512}
# Share of each region's LOD0 triangles an avatar LOD keeps (prompt A9). `face` is the skin the
# face shapes move, `hands` the skin on the hand and finger bones, `rest` everything else on
# every mesh. Face and hands alone are 12,766 triangles on AV-01, over LOD2's whole budget.
# A mesh name gives that mesh its own share in place of `rest`: at 0.12 the hair cards had holes
# (seen in the player, 2026-11-16), and the teeth are barely seen.
# Eyebrows and lashes are so few triangles that thinning them removes them (seen 2026-11-16).
LOD_KEEP = {1: {"face": 1.0, "hands": 1.0, "rest": 0.36, "Eyebrows": 1.0, "Eyelashes": 1.0},
            2: {"face": 0.45, "hands": 0.3, "rest": 0.15, "Hair": 0.36, "Teeth": 0.15,
                "Top": 0.36, "Bottom": 0.36, "Tongue": 0.06,
                "Eyebrows": 1.0, "Eyelashes": 0.5, "Eyes": 0.2}}  # teeth at 0.04 were spikes;
# the shirt and trousers at 0.06 tore at the shoulders, so they and the hair stay as at LOD1
# MPFB vertex groups on the Body that count as face though no face shape moves them: thinned as
# `rest`, the ears went jagged at LOD1 and LOD2.
LOD_FACE_GROUPS = ("ears",)
HAND_BONE_WORDS = ("hand", "thumb", "index", "middle", "ring", "pinky")
LOD_FILE_MB = {1: 12, 2: 4}
MAX_MATERIALS = 6
RIG_BONES = 55  # MPFB game_engine rig (53, no face bones) plus 2 forearm twist bones; the plan said 70
BONES_PER_HAND = 15
SCENE_WEB_TRIS = 50000
SCENE_WEB_MB = 8

# Apple's ARFaceAnchor.BlendShapeLocation order.
ARKIT_52 = (
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft",
    "eyeSquintLeft", "eyeWideLeft",
    "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight",
    "jawForward", "jawLeft", "jawRight", "jawOpen",
    "mouthClose", "mouthFunnel", "mouthPucker", "mouthLeft", "mouthRight",
    "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight",
    "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthPressLeft", "mouthPressRight", "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthUpperUpLeft", "mouthUpperUpRight",
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "noseSneerLeft", "noseSneerRight", "tongueOut",
)

# Runtime names. Every signal the player receives uses these.
VISEMES_15 = ("sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "ih", "oh", "ou")

# MPFB's visemes02 pack uses Meta-style `viseme_*` names; map them to the runtime names.
MPFB_VISEME_MAP = {
    "viseme_sil": "sil", "viseme_PP": "PP", "viseme_FF": "FF", "viseme_TH": "TH",
    "viseme_DD": "DD", "viseme_kk": "kk", "viseme_CH": "CH", "viseme_SS": "SS",
    "viseme_nn": "nn", "viseme_RR": "RR", "viseme_aa": "aa", "viseme_E": "E",
    "viseme_I": "ih", "viseme_O": "oh", "viseme_U": "ou",
}

# Reduced face set for the 5-day build: what the visemes and blinks need.
ARKIT_REDUCED = (
    "eyeBlinkLeft", "eyeBlinkRight", "jawOpen", "mouthClose", "mouthFunnel", "mouthPucker",
    "mouthSmileLeft", "mouthSmileRight", "mouthPressLeft", "mouthPressRight",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "mouthStretchLeft", "mouthStretchRight", "mouthRollLower", "mouthRollUpper", "tongueOut",
)
ARKIT_SETS = {"full": ARKIT_52, "reduced": ARKIT_REDUCED}
CORRECTIVE_PREFIX = "corr_"  # pose correctives (specs/correctives.yaml), driven by joint angles


def is_runtime_key(name):
    """Shape keys the player drives: face shapes, visemes and pose correctives. Every other key
    (MPFB's body and face shaping, the outfit fit) holds a fixed value and is part of the shape."""
    return name in ARKIT_52 or name in VISEMES_15 or name.startswith(CORRECTIVE_PREFIX)

OBJECT_NAMES = ("Body", "Eyes", "Teeth", "Hair", "Top", "Bottom")
CAMERA_PRESETS = ("CAM_close", "CAM_mid", "CAM_wide", "CAM_sign")
ASPECTS = {"16x9": (1280, 720), "9x16": (720, 1280), "1x1": (720, 720)}

_ASSET_ID = re.compile(r"(?<![A-Za-z])((?:AV|SC)-\d{2})(?!\d)")
REQUIRED_SPEC_FIELDS = {
    "avatar": ("id", "type", "name", "height_m", "face.arkit_set", "face.visemes15", "rig.vrm_humanoid",
               "licence.source", "licence.licence"),
    "scene": ("id", "type", "name", "licence.source", "licence.licence"),
}


def repo_root():
    """Return the avatar-assets folder, found from this file's location."""
    return Path(__file__).resolve().parents[3]


def asset_id_from_path(path):
    match = _ASSET_ID.search(str(path).replace("\\", "/"))
    if not match:
        raise ValueError(f"no asset ID (AV-nn or SC-nn) in path: {path}")
    return match.group(1)


def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    if text in ("null", "~", ""):
        return None
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_scalar(item) for item in inner.split(",")] if inner else []
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _parse_spec(text):
    """Parse the YAML subset specs use: nested maps, scalars, inline lists, comments."""
    root = {}
    stack = [(-1, root)]
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split(" #")[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if ":" not in line:
            raise ValueError(f"line {number}: expected 'key: value', got {raw!r}")
        key, _, value = line.strip().partition(":")
        while stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if value.strip():
            parent[key] = _scalar(value)
        else:
            parent[key] = {}
            stack.append((indent, parent[key]))
    return root


def read_yaml(path):
    """Read a small YAML file in the specs subset (recipes such as specs/visemes.yaml)."""
    return _parse_spec(Path(path).read_text(encoding="utf-8"))


def _lookup(spec, dotted):
    node = spec
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def require_spec(asset_id, specs_dir=None):
    """Load specs/<id>.yaml and fail clearly, naming every missing field at once."""
    path = Path(specs_dir or repo_root() / "specs") / f"{asset_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"spec not found: {path}")
    spec = _parse_spec(path.read_text(encoding="utf-8"))
    kind = spec.get("type")
    if kind not in REQUIRED_SPEC_FIELDS:
        raise ValueError(f"{path.name}: 'type' must be one of {sorted(REQUIRED_SPEC_FIELDS)}, got {kind!r}")
    missing = [f for f in REQUIRED_SPEC_FIELDS[kind] if _lookup(spec, f) is None]
    if missing:
        raise ValueError(f"{path.name}: missing required fields: {', '.join(missing)}")
    if kind == "avatar" and _lookup(spec, "face.arkit_set") not in ARKIT_SETS:
        raise ValueError(f"{path.name}: face.arkit_set must be one of {sorted(ARKIT_SETS)}")
    return spec


def arkit_names(spec):
    """The ARKit shapes this avatar declares; QA checks this set, not always all 52."""
    return ARKIT_SETS[_lookup(spec, "face.arkit_set")]


def save_blend_safely(path):
    """Copy any existing file to a timestamped backup, then save. Needs Blender.

    Image paths are stored relative to the saved file ("//textures/skin.png", forward slashes), so
    the .blend finds its textures on another machine or operating system.
    """
    import bpy

    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, f"{path}.{stamp}.bak")
    for image in bpy.data.images:
        if image.source != "FILE" or image.packed_file or not image.filepath:
            continue
        try:
            relative = os.path.relpath(bpy.path.abspath(image.filepath), os.path.dirname(path))
        except ValueError:  # another drive on Windows: no relative path exists
            continue
        image.filepath = "//" + relative.replace("\\", "/")
    bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=False)  # the paths above are already for `path`
    return path
