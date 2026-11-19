"""Landing hero v3, the studio desk (render_desk_scene.py), on a Modal GPU, then encoded for the web.

    cd infra/modal
    uv run modal run --detach desk_app.py::start      # loop + push-through, in parallel; returns at once
    uv run modal run --detach desk_app.py::web        # encode once both are in the volume
    uv run modal volume get avatar-renders desk/web-hero <dir>

A separate app from blender_app.py on purpose: the desk is built from code alone, so its image is
Blender plus one script. blender_app.py uploads the avatars, motion set and add-ons on every run,
which failed three times over this PC's unstable link on 2026-11-19.
Output layout matches the avatar hero, so encode_hero_web.py takes it unchanged:
desk/hero/frames, desk/hero-push/frames, desk/web-hero.
"""
from pathlib import Path

import modal

BLENDER_VERSION = "5.1.2"
BLENDER_URL = (
    f"https://download.blender.org/release/Blender{BLENDER_VERSION.rsplit('.', 1)[0]}/"
    f"blender-{BLENDER_VERSION}-linux-x64.tar.xz"
)
GPU = "L40S"
EXPORT = Path(__file__).resolve().parents[2] / "avatar-assets" / "scripts" / "blender" / "export" if modal.is_local() else Path(".")
SCRIPT = "/work/render_desk_scene.py"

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
    .add_local_file(EXPORT / "render_desk_scene.py", SCRIPT)
)
encode_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg")
    .pip_install("pillow==11.0.0")
    .add_local_file(EXPORT / "encode_hero_web.py", "/work/encode_hero_web.py")
)

app = modal.App("avatar-desk")
RENDERS = modal.Volume.from_name("avatar-renders", create_if_missing=True)


@app.function(image=image, gpu=GPU, cpu=8, memory=32768, timeout=3600, volumes={"/renders": RENDERS})
def render(args: list[str], sub: str) -> dict:
    """render_desk_scene.py into the volume at desk/<sub>."""
    import subprocess
    import time

    out = Path("/renders") / "desk" / sub
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run = subprocess.run(["blender", "--factory-startup", "--background", "--python-exit-code", "1",
                          "--python", SCRIPT, "--", "--out", str(out), *args], capture_output=True, text=True)
    (out / "render.log").write_text(run.stdout + run.stderr, encoding="utf-8")
    RENDERS.commit()
    desk = [line for line in run.stdout.splitlines() if line.startswith("DESK")]
    return {"sub": sub, "exit": run.returncode, "seconds": round(time.time() - started, 1),
            "report": desk[-1] if desk else (run.stdout + run.stderr)[-1500:]}


@app.function(image=encode_image, cpu=16, memory=16384, timeout=1800, volumes={"/renders": RENDERS})
def encode() -> dict:
    """encode_hero_web.py on desk/hero and desk/hero-push; writes desk/web-hero."""
    import subprocess
    import time

    base = Path("/renders") / "desk"
    started = time.time()
    run = subprocess.run(["python", "/work/encode_hero_web.py", "--loop", str(base / "hero"),
                          "--push", str(base / "hero-push"), "--out", str(base / "web-hero")],
                         capture_output=True, text=True)
    RENDERS.commit()
    return {"exit": run.returncode, "seconds": round(time.time() - started, 1), "log": run.stdout + run.stderr}


@app.local_entrypoint()
def start(args: str = "--samples 32 --size 1600x900 --at 150", only: str = "", wait: bool = False):
    """Spawns the loop and the push-through and returns; with --detach they run on without this PC."""
    base, push, skip = args.split(), [], False
    for a in base:  # the push poster is its own frame 1: drop the loop's --at N
        if skip or a == "--at":
            skip = a == "--at"
            continue
        push.append(a)
    jobs = {"hero": base, "hero-push": [*push, "--push", "90"]}
    if only:
        jobs = {only: jobs[only]}
    calls = {sub: render.spawn(a, sub) for sub, a in jobs.items()}
    for sub, call in calls.items():
        print("DESK_SPAWNED", sub, call.object_id, flush=True)
    if wait:
        for sub, call in calls.items():
            print("DESK_DONE", call.get(), flush=True)


@app.local_entrypoint()
def web():
    result = encode.remote()
    print(f"DESK_WEB exit {result['exit']}, {result['seconds']} s")
    print(result["log"][-3000:])
