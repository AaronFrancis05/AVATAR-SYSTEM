"""Convert SignAvatars SMPL-X fits (.pkl) to the .npz motion files preview_sign_motion.py reads (M6).

SignAvatars (ECCV 2024) are SMPL-X fits of recorded signers from How2Sign, WLASL, PHOENIX-2014T and
a HamNoSys dictionary. Licence: non-commercial research only, so these files are internal previews
for review and never ship (LICENSES.yaml SIGN-SIGNAVATARS). Nothing here makes or edits a sign: the
pose values are copied as the fit gives them, with only the SMPL-X mean hand added back.

    python -I tools/sign/signavatars_to_npz.py <dataset dir> <SMPLX_NEUTRAL.npz> <out dir> <subset>/<file>[:<clip>] ...

Each .pkl is a pickle that embeds torch tensors whose loader runs a nested pickle, so it is never
opened with pickle.load or torch.load: the restricted unpickler below (from Aaron's
Landmark_Extraction- project, scripts/signavatars_hands.py) builds only NumPy arrays, dtypes and
OrderedDicts and keeps torch tensors as raw bytes it never runs. SMPLX_NEUTRAL.npz is read with
allow_pickle=False, and only the two arrays used.

`smplx` (T, 182) is [root 3, body 63, left hand 45, right hand 45, jaw 3, shape 10, expression 10,
camera 3]. Hands are stored relative to SMPL-X's mean hand (flat_hand_mean=False), so the output's
pose_hand is fit + hands_mean: absolute rotations, which is what the preview applies. The fits carry
no frame rate; they are taken as 24 fps, as Landmark_Extraction-'s round-trip bench does.

Writes <out dir>/SIGN-SA-<subset>-<clip>.npz (root_orient, pose_body, pose_hand, pose_jaw,
pose_eye zeros, expression, betas, mocap_frame_rate, plus source, clip, licence and left/right hand
valid masks when the file has readable ones).
"""
from __future__ import annotations

import collections
import pickle
import re
import sys
from pathlib import Path

import numpy as np

try:
    from numpy._core import multiarray as _multiarray
except ImportError:  # NumPy < 2
    from numpy.core import multiarray as _multiarray

FPS = 24.0
LICENCE = "SignAvatars: non-commercial research only; internal preview, never shipped"
SUBSETS = {"how2sign": "How2Sign (ASL)", "wlasl": "WLASL (ASL)", "phonex": "PHOENIX-2014T (DGS)",
           "hamnosys": "HamNoSys dictionary"}


class TorchBytes:
    """A torch tensor that was not built: its shape and raw storage bytes."""

    def __init__(self, raw: bytes, shape: tuple[int, ...] | None = None) -> None:
        self.raw, self.shape = raw, shape


def _load_from_bytes(b: bytes) -> TorchBytes:
    return TorchBytes(bytes(b))  # torch.storage._load_from_bytes would run a nested pickle


def _rebuild_tensor_v2(storage: TorchBytes, _offset, size, *_rest) -> TorchBytes:
    return TorchBytes(storage.raw, tuple(size))


def _frombuffer(buf, dtype, shape, order) -> np.ndarray:
    dt = np.dtype(dtype)
    if dt.hasobject:
        raise pickle.UnpicklingError("blocked: object-dtype array")
    return np.frombuffer(buf, dtype=dt).reshape(shape, order=order)


ALLOWED = {
    ("collections", "OrderedDict"): collections.OrderedDict,
    ("numpy", "ndarray"): np.ndarray,
    ("numpy", "dtype"): np.dtype,
    ("numpy.core.multiarray", "_reconstruct"): _multiarray._reconstruct,
    ("numpy._core.multiarray", "_reconstruct"): _multiarray._reconstruct,
    ("numpy.core.numeric", "_frombuffer"): _frombuffer,
    ("numpy._core.numeric", "_frombuffer"): _frombuffer,
    ("torch.storage", "_load_from_bytes"): _load_from_bytes,
    ("torch._utils", "_rebuild_tensor_v2"): _rebuild_tensor_v2,
}


class RestrictedUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        fn = ALLOWED.get((module, name))
        if fn is None:
            raise pickle.UnpicklingError(f"blocked: {module}.{name}")
        return fn


def load(path: Path) -> dict:
    with path.open("rb") as f:
        return RestrictedUnpickler(f, encoding="latin1").load()


def mask(t, n: int) -> np.ndarray | None:
    """A bool mask's values (legacy torch.save keeps the data last), or None."""
    if not isinstance(t, TorchBytes) or t.shape != (n,) or len(t.raw) < n:
        return None
    v = np.frombuffer(t.raw[-n:], dtype=np.uint8)
    return v.astype(bool) if np.all(v <= 1) else None


def convert(clip: dict, hands_mean: np.ndarray) -> dict:
    s = np.asarray(clip["smplx"], dtype=np.float64)
    if s.ndim != 2 or s.shape[1] != 182:
        raise ValueError(f"smplx has shape {s.shape}; expected (T, 182)")
    n = s.shape[0]
    out = {"root_orient": s[:, 0:3], "pose_body": s[:, 3:66], "pose_hand": s[:, 66:156] + hands_mean,
           "pose_jaw": s[:, 156:159], "pose_eye": np.zeros((n, 6)), "betas": s[:, 159:169],
           "expression": s[:, 169:179], "mocap_frame_rate": np.array(FPS)}
    for side in ("left", "right"):
        m = mask(clip.get(f"{side}_valid"), n)
        if m is not None:
            out[f"{side}_valid"] = m
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(__doc__)
        return 2
    data, model_path, out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    model = np.load(model_path, allow_pickle=False)
    hands_mean = np.concatenate([model["hands_meanl"].reshape(-1), model["hands_meanr"].reshape(-1)]).astype(np.float64)
    out.mkdir(parents=True, exist_ok=True)
    for spec in argv[3:]:
        rel, _, key = spec.partition(":")
        path = data / rel
        subset = rel.split("_", 1)[0]
        if subset not in SUBSETS:
            raise SystemExit(f"{rel}: unknown subset {subset!r}")
        d = load(path)
        clip = d if "smplx" in d else d[key] if key else next(iter(d.values()))  # PHOENIX files hold several
        name = key or path.stem
        motion = convert(clip, hands_mean)
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name).strip("_")
        target = out / f"SIGN-SA-{subset}-{safe}.npz"
        np.savez(target, **motion, source=np.array(f"{SUBSETS[subset]} via SignAvatars: {rel}"
                                                   + (f":{key}" if key else "")),
                 clip=np.array(name), licence=np.array(LICENCE))
        valid = {s: f"{int(motion[f'{s}_valid'].sum())}/{len(motion[f'{s}_valid'])}"
                 for s in ("left", "right") if f"{s}_valid" in motion}
        print(f"{target.name}: {motion['pose_body'].shape[0]} frames ({motion['pose_body'].shape[0] / FPS:.2f} s), "
              f"hands valid {valid or 'unknown'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
