"""A8: the 12 test poses of MO-RIG-TEST, built from world directions (prompt A8).

Every pose aims bones at armature-space directions, solves the elbow for a wrist target, turns
the hand to a finger and palm direction, then curls fingers about the palm normal. Nothing
depends on the rig's bone roll, so the same table drives any MPFB game_engine avatar.
Directions are for the left side (+X is the character's left, -Y is front); "both" mirrors
them to the right.

A hand turn that rolls about the forearm goes on the hand bone, as motion data delivers it; the
forearm twist bone (specs/correctives.yaml `twist_bones`) spreads it along the forearm. A
TWIST_SHARE above zero puts that share of the roll on the forearm bone instead, which is how a
rig without twist bones had to be posed.
"""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

POSE_FRAMES = 10  # MO-RIG-TEST holds pose i at frame 1 + i * POSE_FRAMES
TWIST_SHARE = 0.0
FINGERS = ("index", "middle", "ring", "pinky")
PINCH_BONE_GAP = 0.016  # thumb and index bone tips this far apart: the finger pads touch

# Finger angles in degrees, proximal to distal, plus an optional spread toward the thumb side.
# Thumb: (oppose across the palm, then curl of the two outer bones). Negative oppose = out.
_FIST = {"index": (75, 95, 55), "middle": (80, 95, 55), "ring": (85, 95, 55), "pinky": (90, 95, 50)}
HAND_SHAPES = {
    "relaxed": {"index": (8, 12, 8), "middle": (10, 14, 8), "ring": (12, 16, 10), "pinky": (14, 18, 10),
                "thumb": (5, 5, 5)},
    "fist": {**_FIST, "thumb": (35, 35, 40)},
    "open": {"index": (0, 0, 0, 10), "middle": (0, 0, 0, 0), "ring": (0, 0, 0, -8), "pinky": (0, 0, 0, -16),
             "thumb": (-20, 0, 0)},
    "pinch": {"index": (40, 40, 25), "middle": (25, 30, 15), "ring": (30, 35, 15), "pinky": (35, 35, 15),
              "thumb": (40, 15, 20), "thumb_to": "index_03"},  # thumb solved onto the index tip
    "point": {**_FIST, "index": (0, 0, 0), "thumb": (40, 30, 30)},
    "thumbs_up": {**_FIST, "thumb": (-15, 0, 0)},
}

# Wrist in front of the chest, elbow down, for the hand-shape poses.
_PRESENT = {"reach": ((0.20, -0.28, 1.12), (0.3, 0.2, -1.0)), "hand": ((0.0, -0.15, 1.0), (0.0, -1.0, 0.0))}

# name: {"both" | "l": {aim: {bone: dir}, reach: (wrist, pole), hand: (finger dir, palm dir), fingers}}
POSES = {
    "t_pose": {"both": {"aim": {"upperarm": (1, 0, 0), "lowerarm": (1, 0, 0)},
                        "hand": ((1, 0, 0), (0, 0, -1))}},
    "a_pose": {},  # the MPFB rest pose is an A-pose (upper arm about 47 degrees down)
    # No hand turn: palms stay where the raise leaves them. Turning them inward needs about 176
    # degrees of roll, which a real arm makes at the shoulder, not the forearm.
    "arms_up": {"both": {"aim": {"clavicle": (0.9, 0, 0.35), "upperarm": (0.12, 0, 1), "lowerarm": (0.05, 0, 1)}}},
    "fist": {"l": {**_PRESENT, "fingers": "fist"}},
    "open_hand": {"l": {**_PRESENT, "fingers": "open"}},
    "pinch": {"l": {**_PRESENT, "fingers": "pinch"}},
    "point": {"l": {**_PRESENT, "fingers": "point"}},
    "thumbs_up": {"l": {"reach": _PRESENT["reach"], "hand": ((0, -1, 0.15), (-1, 0, 0)), "fingers": "thumbs_up"}},
    # Not mirrored: mirrored forearms share one plane and pass through each other. The left
    # forearm lies on top and in front, the right one under it and nearer the body, its elbow
    # brought forward to clear the shirt. Wrists stop near the midline so the elbows stay out at
    # the sides; hands lie flat, not gripping, since a grip puts the hand into the other arm.
    # The lower palm faces the body: turned palm-up, the forearm twist folded the right elbow.
    "crossed_arms": {"l": {"reach": ((-0.06, -0.30, 1.19), (0.4, -0.2, -1.0)),
                           "hand": ((-1, 0.25, -0.1), (0, 0.4, -0.9)), "fingers": "relaxed"},
                     "r": {"reach": ((-0.03, -0.26, 1.05), (1.0, -0.2, -0.6)),
                           "hand": ((-1, 0.2, 0.0), (0, 0.9, -0.3)), "fingers": "relaxed"}},
    # Forearms forward of the chest, fingertips 4 cm apart.
    "hands_at_chest": {"both": {"aim": {"upperarm": (0.27, -0.5, -0.82), "lowerarm": (-0.38, -0.35, 0.86)},
                                "fingers": "relaxed"}},
    # Palm on the cheek, fingertips below the eye.
    "hand_at_face": {"l": {"reach": ((0.12, -0.12, 1.40), (0.4, -0.3, -0.9)),
                           "hand": ((-0.15, -0.1, 1), (-0.9, 0.4, 0)), "fingers": "relaxed"}},
    "wave": {"l": {"aim": {"clavicle": (0.9, 0, 0.25), "upperarm": (1, -0.15, 0.1), "lowerarm": (0.15, -0.2, 1)},
                   "hand": ((0.15, -0.1, 1), (0, -1, 0)), "fingers": "open"}},
}


def _update():
    bpy.context.view_layer.update()


def _mirror(v, side):
    return Vector((-v[0], v[1], v[2])) if side == "r" else Vector(v)


def head(rig, name):
    return rig.pose.bones[name].head.copy()


def direction(rig, name):
    bone = rig.pose.bones[name]
    return (bone.tail - bone.head).normalized()


def rotate(rig, name, rotation):
    """Turn a bone (and its children) by an armature-space rotation about its head."""
    bone = rig.pose.bones[name]
    pivot = bone.head.copy()
    bone.matrix = Matrix.Translation(pivot) @ rotation.to_matrix().to_4x4() @ Matrix.Translation(-pivot) @ bone.matrix
    _update()


def aim(rig, name, target):
    rotate(rig, name, direction(rig, name).rotation_difference(Vector(target).normalized()))


def reach(rig, side, wrist, pole):
    """Two-bone solve: put the wrist at `wrist`, bending the elbow toward `pole`."""
    upper, lower = f"upperarm_{side}", f"lowerarm_{side}"
    shoulder = head(rig, upper)
    l1, l2 = rig.data.bones[upper].length, rig.data.bones[lower].length
    to_wrist = wrist - shoulder
    dist = min(to_wrist.length, (l1 + l2) * 0.999)
    along = to_wrist.normalized()
    bend = (pole - along * pole.dot(along)).normalized()
    x = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    elbow = shoulder + along * x + bend * math.sqrt(max(l1 * l1 - x * x, 0.0))
    aim(rig, upper, elbow - shoulder)
    aim(rig, lower, wrist - head(rig, lower))


def palm_normal(rig, side):
    """Unit normal out of the palm: the side of the hand plane the thumb tip is on at rest."""
    h = head(rig, f"hand_{side}")
    normal = (head(rig, f"index_01_{side}") - h).cross(head(rig, f"pinky_01_{side}") - h).normalized()
    return normal if (rig.pose.bones[f"thumb_03_{side}"].tail - h).dot(normal) > 0 else -normal


def _hand_frame(finger, palm):
    finger = Vector(finger).normalized()
    palm = Vector(palm)
    palm = (palm - finger * palm.dot(finger)).normalized()
    return Matrix((finger, palm, finger.cross(palm))).transposed()


def orient_hand(rig, side, finger, palm, twist_share=TWIST_SHARE):
    """Turn the hand so hand->middle knuckle points along `finger` and the palm faces `palm`."""
    hand = f"hand_{side}"
    target = _hand_frame(finger, palm)

    def needed():
        current = _hand_frame(head(rig, f"middle_01_{side}") - head(rig, hand), palm_normal(rig, side))
        return (target @ current.inverted()).to_quaternion()

    turn = needed()
    if twist_share:
        axis = direction(rig, f"lowerarm_{side}")
        roll = 2.0 * math.atan2(Vector((turn.x, turn.y, turn.z)).dot(axis), turn.w)
        roll = (roll + math.pi) % (2 * math.pi) - math.pi
        rotate(rig, f"lowerarm_{side}", Quaternion(axis, roll * twist_share))
        turn = needed()
    rotate(rig, hand, turn)


def shape_hand(rig, side, shape):
    normal = palm_normal(rig, side)
    radial = (head(rig, f"index_01_{side}") - head(rig, f"pinky_01_{side}")).normalized()
    for finger in FINGERS:
        angles = shape[finger]
        names = [f"{finger}_0{i}_{side}" for i in (1, 2, 3)]
        if len(angles) > 3 and angles[3]:
            spread_axis = direction(rig, names[0]).cross(radial).normalized()
            rotate(rig, names[0], Quaternion(spread_axis, math.radians(angles[3])))
        hinge = direction(rig, names[0]).cross(normal).normalized()  # positive curls toward the palm
        for name, angle in zip(names, angles[:3]):
            rotate(rig, name, Quaternion(hinge, math.radians(angle)))
    if "thumb_to" in shape:
        target = rig.pose.bones[f"{shape['thumb_to']}_{side}"].tail.copy()
        trials = [(o, c2, c3) for o in range(10, 85, 5) for c2 in range(-10, 60, 10) for c3 in range(0, 60, 20)]
        best = min(trials, key=lambda t: abs(_thumb(rig, side, normal, t, target) - PINCH_BONE_GAP))
        _thumb(rig, side, normal, best)
    else:
        _thumb(rig, side, normal, shape["thumb"])


def _thumb(rig, side, normal, angles, target=None):
    """Pose the thumb from rest (oppose across the palm, curl two outer bones); tip gap to target."""
    names = [f"thumb_0{i}_{side}" for i in (1, 2, 3)]
    for name in names:
        rig.pose.bones[name].matrix_basis.identity()
    _update()
    oppose, curl2, curl3 = angles
    across = (head(rig, f"pinky_01_{side}") - head(rig, names[0])).normalized()
    rotate(rig, names[0], Quaternion(direction(rig, names[0]).cross(across).normalized(), math.radians(oppose)))
    bend = (normal + across).normalized()
    hinge = direction(rig, names[1]).cross(bend).normalized()
    for name, angle in ((names[1], curl2), (names[2], curl3)):
        rotate(rig, name, Quaternion(hinge, math.radians(angle)))
    return (rig.pose.bones[names[2]].tail - target).length if target is not None else 0.0


def reset(rig):
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    _update()


def apply(rig, pose, twist_share=TWIST_SHARE):
    """Put the rig in one POSES entry, from rest."""
    reset(rig)
    for key, part in pose.items():
        for side in (("l", "r") if key == "both" else (key,)):
            for bone, target in part.get("aim", {}).items():
                aim(rig, f"{bone}_{side}", _mirror(target, side))
            if "reach" in part:
                wrist, pole = part["reach"]
                reach(rig, side, _mirror(wrist, side), _mirror(pole, side))
            if "hand" in part:
                finger, palm = part["hand"]
                orient_hand(rig, side, _mirror(finger, side), _mirror(palm, side), twist_share)
            if "fingers" in part:
                shape_hand(rig, side, HAND_SHAPES[part["fingers"]])


def pose_frames():
    return {name: 1 + i * POSE_FRAMES for i, name in enumerate(POSES)}
