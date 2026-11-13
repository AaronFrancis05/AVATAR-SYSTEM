"""Blender 5.1.2 on a Modal GPU for the avatar asset checks (A8 rig check first).

    cd infra/modal
    uv run modal run blender_app.py::main            # one EEVEE frame: proves the GPU path works
    uv run modal run blender_app.py::check --id AV-01 [--flags "--no-audit"] [--baseline <json>]
                                                     # A8 rig check; outputs land in renders/rig/<id>-modal
    uv run modal run blender_app.py::check --id AV-01 --blend <trial.blend> --out <dir>
                                                     # the same check on a trial build, not the master
    uv run modal run blender_app.py::build --id AV-01 --only correctives --save <trial.blend> [--blend <trial.blend>]
                                                     # one build_avatar.py step, saved as a trial build

Scripts, specs and the avatar folder are mounted from the working tree at each run.

The image matches the local Blender (5.1.2) and carries the same add-ons the rig check loads
(VRM 4.10.4, MPFB), copied from this PC's Blender extensions folder so versions match.
GPU: L40S by default (Ada, RT cores, 48 GB): Blender renders on the graphics pipeline, which the
H100/A100/B200 compute cards lack. Override with AVATAR_MODAL_GPU=L4 for a cheaper run.
"""
import os
from pathlib import Path

import modal

BLENDER_VERSION = "5.1.2"
BLENDER_URL = (
    f"https://download.blender.org/release/Blender{BLENDER_VERSION.rsplit('.', 1)[0]}/"
    f"blender-{BLENDER_VERSION}-linux-x64.tar.xz"
)
GPU = os.environ.get("AVATAR_MODAL_GPU", "L40S")
CPU = 8
MEMORY_MB = 32768

EXT_DIR = Path(os.environ.get("APPDATA", "")) / "Blender Foundation" / "Blender" / "5.1" / "extensions" / "user_default"
REMOTE_EXT = "/root/.config/blender/5.1/extensions/user_default"
# Local paths only resolve on this PC; inside the container the file sits at /root.
ASSETS = Path(__file__).resolve().parents[2] / "avatar-assets" if modal.is_local() else Path(".")
REMOTE_ASSETS = "/work/avatar-assets"
ADDONS = ("bl_ext.user_default.vrm", "bl_ext.user_default.mpfb")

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
    # NVIDIA's EGL/Vulkan libraries are only mounted when the container asks for graphics.
    .env({"NVIDIA_DRIVER_CAPABILITIES": "all"})
    .add_local_dir(EXT_DIR / "vrm", f"{REMOTE_EXT}/vrm", copy=True)
    .add_local_dir(EXT_DIR / "mpfb", f"{REMOTE_EXT}/mpfb", copy=True)
    # MPFB's asset library (clothes, skins, hair): outfit_garments() looks the outfit's .mhclo up here.
    .add_local_dir(EXT_DIR.parent / ".user" / "user_default" / "mpfb" / "data",
                   f"{REMOTE_EXT.replace('/user_default', '/.user/user_default')}/mpfb/data", copy=True)
    # Enable both add-ons the way an install does and save the preferences; the --addons flag
    # loads them without preferences, and both add-ons fail when theirs are missing.
    .run_commands(
        "blender -b --python-exit-code 1 --python-expr \"import bpy; "
        + "".join(f"bpy.ops.preferences.addon_enable(module='{m}'); " for m in ADDONS)
        + "bpy.ops.wm.save_userpref()\""
    )
    # The working tree, mounted at each run (not baked), so uncommitted script edits run as they are.
    .add_local_dir(ASSETS / "scripts" / "blender", f"{REMOTE_ASSETS}/scripts/blender",
                   ignore=["**/__pycache__/**", "**/.ruff_cache/**"])
    .add_local_dir(ASSETS / "specs", f"{REMOTE_ASSETS}/specs")
    .add_local_dir(ASSETS / "assets" / "avatars", f"{REMOTE_ASSETS}/assets/avatars",
                   ignore=["**/*.bak", "**/*.blend1"])
)

app = modal.App("avatar-blender", image=image)

# A .blend saved before save_blend_safely stored relative paths holds absolute Windows paths, which
# do not exist here. Point any image that does not resolve at the textures folder beside the
# .blend, in memory only, and fail if a file is still missing.
REMAP_IMAGES_PY = r"""
import bpy, ntpath, os, sys
from pathlib import Path
folder = Path(bpy.data.filepath).parent / "textures"
missing, remapped = [], 0
for image in bpy.data.images:
    if image.source != "FILE" or image.packed_file:
        continue
    if os.path.exists(bpy.path.abspath(image.filepath)):
        continue
    target = folder / ntpath.basename(image.filepath)
    if target.exists():
        image.filepath = str(target)
        image.reload()
        remapped += 1
    else:
        missing.append(image.name)
print("REMAP images", len(bpy.data.images), "remapped", remapped, "missing", missing)
if missing:
    sys.exit("textures missing in the container: " + ", ".join(missing))
"""

PROBE_PY = r"""
import time, bpy, gpu
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = scene.render.resolution_y = 512
scene.render.filepath = "/tmp/probe.png"
t = time.time()
bpy.ops.render.render(write_still=True)
print("PROBE engine", scene.render.engine, "render_s", round(time.time() - t, 2))
print("PROBE backend", gpu.platform.backend_type_get(), "|", gpu.platform.vendor_get(), "|", gpu.platform.renderer_get())
import addon_utils
print("PROBE addons", sorted(m.__name__ for m in addon_utils.modules() if "vrm" in m.__name__ or "mpfb" in m.__name__))
"""


@app.function(gpu=GPU, cpu=CPU, memory=MEMORY_MB, timeout=600)
def probe() -> bytes:
    import subprocess

    subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv"], check=False)
    subprocess.run("ls /usr/lib/x86_64-linux-gnu | grep -iE 'nvidia|EGL' | head -20", shell=True, check=False)
    out = subprocess.run(
        ["blender", "-b", "--factory-startup", "--python-expr", PROBE_PY],
        capture_output=True, text=True,
    )
    print("\n".join(l for l in (out.stdout + out.stderr).splitlines()
                    if "PROBE" in l or "rror" in l or "EGL" in l or "GPU" in l or "Vulkan" in l)[-4000:])
    print("blender exit", out.returncode)
    return Path("/tmp/probe.png").read_bytes() if Path("/tmp/probe.png").exists() else b""


def _trial_blend(blend: str, data: bytes) -> str:
    """Put a trial build where it finds the avatar's textures: its own folder, textures linked in."""
    folder = Path("/tmp/trial")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trial.blend").write_bytes(data)
    link = folder / "textures"
    if not link.exists():
        link.symlink_to((Path(REMOTE_ASSETS) / blend).parent / "textures")
    return str(folder / "trial.blend")


@app.function(cpu=CPU, memory=MEMORY_MB, timeout=3600)
def build_step(avatar_id: str, blend: str, only: str, trial: bytes | None) -> dict:
    """One build_avatar.py step on the master or a trial build, saved elsewhere. No GPU: nothing renders.

    Runs in a copy of the avatar's folder, so the saved file sits beside `textures` and stores the
    same relative image paths ("//textures/...") a build on the PC would.
    """
    import shutil
    import subprocess
    import time

    work = Path("/tmp/build") / Path(blend).parent.name
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree((Path(REMOTE_ASSETS) / blend).parent, work)
    source = work / Path(blend).name
    if trial:
        source = work / "trial.blend"
        source.write_bytes(trial)
    built = work / "built.blend"
    started = time.time()
    run = subprocess.run(
        ["blender", str(source), "--background", "--python-exit-code", "1",
         "--python", f"{REMOTE_ASSETS}/scripts/blender/avatars/build_avatar.py", "--",
         "--id", avatar_id, "--only", only, "--save-as", str(built)],
        capture_output=True, text=True,
    )
    return {"exit": run.returncode, "seconds": round(time.time() - started, 1), "log": run.stdout + run.stderr,
            "blend": built.read_bytes() if built.exists() else b""}


@app.function(gpu=GPU, cpu=CPU, memory=MEMORY_MB, timeout=3600)
def rig_check(avatar_id: str, blend: str, flags: list[str], baseline: str | None, trial: bytes | None = None) -> dict:
    """A8 rig check (rig_check.py) for one avatar. Returns the log, exit code, seconds and a zip of the outputs."""
    import io
    import subprocess
    import time
    import zipfile

    source = _trial_blend(blend, trial) if trial else f"{REMOTE_ASSETS}/{blend}"
    out = Path("/tmp/out")
    out.mkdir(parents=True, exist_ok=True)
    args = ["--id", avatar_id, "--out", str(out), *flags]
    if baseline is not None:
        Path("/tmp/baseline.json").write_text(baseline, encoding="utf-8")
        args += ["--baseline", "/tmp/baseline.json"]
    started = time.time()
    run = subprocess.run(
        ["blender", source, "--background", "--python-exit-code", "1",
         "--python-expr", REMAP_IMAGES_PY, "--python", f"{REMOTE_ASSETS}/scripts/blender/avatars/rig_check.py", "--", *args],
        capture_output=True, text=True,
    )
    seconds = round(time.time() - started, 1)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    return {"exit": run.returncode, "seconds": seconds, "log": run.stdout + run.stderr, "zip": packed.getvalue()}


@app.local_entrypoint()
def _master(id: str) -> str:
    import sys

    blends = [p for p in (ASSETS / "assets" / "avatars").glob(f"{id}_*/{id}_*.blend") if "--" not in p.name]
    if len(blends) != 1:
        sys.exit(f"expected one base .blend for {id}, found {[p.name for p in blends]}")
    return blends[0].relative_to(ASSETS).as_posix()


@app.local_entrypoint()
def build(id: str = "AV-01", only: str = "correctives", save: str = "", blend: str = ""):
    """uv run modal run blender_app.py::build --id AV-01 --only correctives --save <trial.blend> [--blend <trial.blend>]"""
    import sys

    if not save:
        sys.exit("--save <path> is required: a build here never writes the master")
    result = build_step.remote(id, _master(id), only, Path(blend).read_bytes() if blend else None)
    Path(save).with_suffix(".build.log").write_text(result["log"], encoding="utf-8")
    if result["exit"] or not result["blend"]:
        print(result["log"][-3000:])
        sys.exit(result["exit"] or 1)
    Path(save).write_bytes(result["blend"])
    print(f"build {id} --only {only}: {result['seconds']} s, {len(result['blend'])} bytes -> {save}")
    for line in result["log"].splitlines():
        if line.startswith("{'blend'"):
            print(line[:1500])


@app.local_entrypoint()
def check(id: str = "AV-01", flags: str = "", baseline: str = "", out: str = "", blend: str = ""):
    """uv run modal run blender_app.py::check --id AV-01 [--flags "--no-audit"] [--baseline <json>] [--out <dir>]
    [--blend <trial.blend>]"""
    import io
    import sys
    import zipfile

    if blend and not out:
        sys.exit("--out <dir> is required with --blend, so a trial's outputs do not land beside the master's")
    target = Path(out) if out else ASSETS / "renders" / "rig" / f"{id}-modal"
    result = rig_check.remote(
        id, _master(id), flags.split(),
        Path(baseline).read_text(encoding="utf-8") if baseline else None,
        Path(blend).read_bytes() if blend else None,
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / "check.log").write_text(result["log"], encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(result["zip"])) as z:
        z.extractall(target)
        files = len(z.namelist())
    print(f"rig check {id} on {GPU}: exit {result['exit']}, {result['seconds']} s, {files} files -> {target}")
    for line in result["log"].splitlines():
        if line.startswith(("FLAGGED", "SHEET", "WORSE", "PROOF", "Error", "Traceback")):
            print(line[:400])
    if result["exit"]:
        print(result["log"][-3000:])
        sys.exit(result["exit"])


@app.local_entrypoint()
def main():
    png = probe.remote()
    print("probe.png bytes:", len(png))
