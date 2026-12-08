"""Blender motion jobs on a Modal GPU that upload only what they need (M3 gestures first).

    cd infra/modal
    uv run modal run motion_app.py::gestures --id AV-01 [--out <dir>]
                                                     # make_gestures.py: build, measure, key-pose
                                                     # stills and the five-gesture sequence;
                                                     # outputs land in renders/motion/gestures
    uv run modal run motion_app.py::listening --id AV-01 [--out <dir>]
                                                     # make_listening.py: build, measure and the 12 s
                                                     # idle-plus-clips sequence (M2 VERIFY);
                                                     # outputs land in renders/motion/listening
    uv run modal run motion_app.py::expressions [--ids AV-01,AV-02] [--out <dir>]
                                                     # make_expressions.py: measure and face stills
                                                     # per avatar (M4 contact sheet);
                                                     # outputs land in renders/motion/expressions

blender_app.py's image mounts the whole avatars folder (about 416 MB with backups, variants and
web exports), and Modal sets up every function's image in an app on each run. From this PC that
upload dropped its connection three times on 2026-12-03 (2,739 closed SSL connections, then a
reset), so nothing ran. This app mounts only each stock avatar's master .blend, the textures it
loads (26 of the folder's 27 MB on AV-01) and the scripts: about 32 MB an avatar, cached by Modal
after the first good upload. It skips the VRM and MPFB add-ons, which posing and rendering do not need.
"""
import sys
from pathlib import Path, PurePosixPath

import modal

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_app import ASSETS, BLENDER_URL, CPU, GPU, MEMORY_MB, REMAP_IMAGES_PY, REMOTE_ASSETS  # noqa: E402

AVATARS = ("AV-01", "AV-02")  # the avatars whose master files and textures the image carries


def master(avatar_id: str) -> Path:
    """The avatar's one base .blend (not a variant like AV-01_Amara--long-wavy.blend)."""
    blends = [p for p in (ASSETS / "assets" / "avatars").glob(f"{avatar_id}_*/{avatar_id}_*.blend") if "--" not in p.name]
    if len(blends) != 1:
        raise SystemExit(f"expected one base .blend for {avatar_id}, found {[p.name for p in blends]}")
    return blends[0]


# Modal imports this file again inside the container, where the local files do not exist and the
# mounts are not built, but it still checks that every remote path is absolute: give it stand-ins.
if modal.is_local():
    _BLENDS = {a: master(a) for a in AVATARS}
    _REMOTE = {a: f"{REMOTE_ASSETS}/{b.relative_to(ASSETS).as_posix()}" for a, b in _BLENDS.items()}
else:
    _BLENDS = {a: Path(f"/unused/{a}.blend") for a in AVATARS}
    _REMOTE = {a: f"/unused/{a}.blend" for a in AVATARS}

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install(
        "wget", "xz-utils", "libx11-6", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1",
        "libxkbcommon0", "libsm6", "libice6", "libgl1", "libegl1", "libglvnd0", "libgles2",
        "libvulkan1", "libwayland-client0", "libwayland-egl1", "libdecor-0-0", "libtbb12",
    )
    .run_commands(
        f"wget -q {BLENDER_URL} -O /tmp/blender.tar.xz",
        "mkdir -p /opt/blender && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1",
        "rm /tmp/blender.tar.xz",
        "ln -s /opt/blender/blender /usr/local/bin/blender",
    )
    .env({"NVIDIA_DRIVER_CAPABILITIES": "all"})
    .add_local_python_source("blender_app")
    .add_local_dir(ASSETS / "scripts" / "blender", f"{REMOTE_ASSETS}/scripts/blender",
                   ignore=["**/__pycache__/**", "**/.ruff_cache/**"])
    .add_local_dir(ASSETS / "specs", f"{REMOTE_ASSETS}/specs")
    # The idle loops, under the listening clips in the M2 sequence render (0.9 MB).
    .add_local_file(ASSETS / "assets" / "motion" / "master" / "idle.blend", f"{REMOTE_ASSETS}/assets/motion/master/idle.blend")
)
for _id in AVATARS:
    image = image.add_local_file(_BLENDS[_id], _REMOTE[_id]).add_local_dir(
        _BLENDS[_id].parent / "textures", str(PurePosixPath(_REMOTE[_id]).parent / "textures"))

app = modal.App("avatar-motion", image=image)


@app.function(gpu=GPU, cpu=CPU, memory=MEMORY_MB, timeout=1800)
def gestures_render(avatar_id: str, blend: str) -> dict:
    """M3 gestures (make_gestures.py) built, measured and rendered: key-pose stills and the sequence."""
    import io
    import subprocess
    import time
    import zipfile

    out = Path("/tmp/gestures")
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run = subprocess.run(
        ["blender", blend, "--background", "--python-exit-code", "1",
         "--python-expr", REMAP_IMAGES_PY, "--python", f"{REMOTE_ASSETS}/scripts/blender/motion/make_gestures.py",
         "--", "--id", avatar_id, "--out", "/tmp/gestures.blend", "--render", str(out)],
        capture_output=True, text=True,
    )
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    return {"exit": run.returncode, "seconds": round(time.time() - started, 1),
            "log": run.stdout + run.stderr, "zip": packed.getvalue()}


@app.local_entrypoint()
def gestures(id: str = "AV-01", out: str = ""):
    """uv run modal run motion_app.py::gestures --id AV-01 [--out <dir>]: renders/motion/gestures by default"""
    import io
    import zipfile

    if id not in AVATARS:
        raise SystemExit(f"this image carries {AVATARS} only; add {id} to AVATARS in motion_app.py")
    target = Path(out) if out else ASSETS / "renders" / "motion" / "gestures"
    result = gestures_render.remote(id, _REMOTE[id])
    target.mkdir(parents=True, exist_ok=True)
    (target / "render.log").write_text(result["log"], encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(result["zip"])) as z:
        z.extractall(target)
        files = len(z.namelist())
    print(f"gestures {id} on {GPU}: exit {result['exit']}, {result['seconds']} s, {files} files -> {target}")
    for line in result["log"].splitlines():
        if line.startswith(("GESTURES", "REMAP", "Error", "Traceback")):
            print(line[:300])
    if result["exit"]:
        print(result["log"][-3000:])
        raise SystemExit(result["exit"])


@app.function(gpu=GPU, cpu=CPU, memory=MEMORY_MB, timeout=1800)
def expressions_render(jobs: list[tuple[str, str]]) -> dict:
    """M4 expressions (make_expressions.py) measured and rendered on each (avatar, .blend)."""
    import io
    import subprocess
    import time
    import zipfile

    out = Path("/tmp/expressions")
    out.mkdir(parents=True, exist_ok=True)
    started, logs, codes = time.time(), [], []
    for avatar_id, blend in jobs:
        run = subprocess.run(
            ["blender", blend, "--background", "--python-exit-code", "1",
             "--python-expr", REMAP_IMAGES_PY, "--python", f"{REMOTE_ASSETS}/scripts/blender/motion/make_expressions.py",
             "--", "--id", avatar_id, "--out", f"/tmp/{avatar_id}_expressions.blend", "--render", str(out)],
            capture_output=True, text=True,
        )
        logs.append(f"===== {avatar_id}\n{run.stdout}{run.stderr}")
        codes.append(run.returncode)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    return {"exit": max(codes), "seconds": round(time.time() - started, 1), "log": "\n".join(logs), "zip": packed.getvalue()}


@app.local_entrypoint()
def expressions(ids: str = ",".join(AVATARS), out: str = ""):
    """uv run modal run motion_app.py::expressions [--ids AV-01,AV-02] [--out <dir>]: renders/motion/expressions"""
    import io
    import zipfile

    wanted = [i.strip() for i in ids.split(",") if i.strip()]
    unknown = [i for i in wanted if i not in AVATARS]
    if unknown:
        raise SystemExit(f"this image carries {AVATARS} only; add {unknown} to AVATARS in motion_app.py")
    target = Path(out) if out else ASSETS / "renders" / "motion" / "expressions"
    result = expressions_render.remote([(i, _REMOTE[i]) for i in wanted])
    target.mkdir(parents=True, exist_ok=True)
    (target / "render.log").write_text(result["log"], encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(result["zip"])) as z:
        z.extractall(target)
        files = len(z.namelist())
    print(f"expressions {wanted} on {GPU}: exit {result['exit']}, {result['seconds']} s, {files} files -> {target}")
    for line in result["log"].splitlines():
        if line.startswith(("=====", "EXPRESSIONS", "REMAP", "Error", "Traceback")) or "nothing written" in line:
            print(line[:300])
    if result["exit"]:
        print(result["log"][-3000:])
        raise SystemExit(result["exit"])


@app.function(gpu=GPU, cpu=CPU, memory=MEMORY_MB, timeout=1800)
def listening_render(avatar_id: str, blend: str) -> dict:
    """M2 listening clips (make_listening.py) built, measured and rendered over MO-IDLE-01."""
    import io
    import subprocess
    import time
    import zipfile

    out = Path("/tmp/listening")
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run = subprocess.run(
        ["blender", blend, "--background", "--python-exit-code", "1",
         "--python-expr", REMAP_IMAGES_PY, "--python", f"{REMOTE_ASSETS}/scripts/blender/motion/make_listening.py",
         "--", "--id", avatar_id, "--out", "/tmp/listening.blend", "--render", str(out)],
        capture_output=True, text=True,
    )
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    return {"exit": run.returncode, "seconds": round(time.time() - started, 1),
            "log": run.stdout + run.stderr, "zip": packed.getvalue()}


@app.local_entrypoint()
def listening(id: str = "AV-01", out: str = ""):
    """uv run modal run motion_app.py::listening --id AV-01 [--out <dir>]: renders/motion/listening by default"""
    import io
    import zipfile

    if id not in AVATARS:
        raise SystemExit(f"this image carries {AVATARS} only; add {id} to AVATARS in motion_app.py")
    target = Path(out) if out else ASSETS / "renders" / "motion" / "listening"
    result = listening_render.remote(id, _REMOTE[id])
    target.mkdir(parents=True, exist_ok=True)
    (target / "render.log").write_text(result["log"], encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(result["zip"])) as z:
        z.extractall(target)
        files = len(z.namelist())
    print(f"listening {id} on {GPU}: exit {result['exit']}, {result['seconds']} s, {files} files -> {target}")
    for line in result["log"].splitlines():
        if line.startswith(("LISTENING", "SEQUENCE", "REMAP", "Error", "Traceback")):
            print(line[:400])
    if result["exit"]:
        print(result["log"][-3000:])
        raise SystemExit(result["exit"])
