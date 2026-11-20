"""Landing v5 audience islands as looping clips (render_audience_scenes.py --frames N) on a Modal GPU.

    cd infra/modal
    uv run python audience_app.py                                # upload the inputs to the volume (resumable)
    uv run modal run audience_app.py::pilot                      # 2 frames of one shot: seconds per frame
    uv run modal run --detach audience_app.py::start             # the four close-ups in parallel
    uv run modal run audience_app.py::web                        # encode once all four are in the volume
    uv run modal volume get avatar-renders audiences/web <dir>

Same lean shape as desk_app.py: Blender, one script, and only the inputs that script reads (the
Poly Haven props and HDRI, CC0, from tools/design/fetch_outside_assets.py, and the device screens
from tools/design/make_screen_textures.py). Frames are transparent PNGs; the web files are VP9
WebM with alpha (Chrome, Edge, Firefox). Safari keeps the still the page already has.

The inputs (117 files, 40 MB) live in the avatar-renders volume under audiences-inputs/, uploaded
once, a file at a time with retries, by running this file with python: on 2026-11-20 two runs that
baked them into the image both lost the connection mid-upload over this PC's link.
"""
from pathlib import Path

import modal

BLENDER_VERSION = "5.1.2"
BLENDER_URL = (
    f"https://download.blender.org/release/Blender{BLENDER_VERSION.rsplit('.', 1)[0]}/"
    f"blender-{BLENDER_VERSION}-linux-x64.tar.xz"
)
GPU = "L40S"
SHOTS = ("education", "health", "media", "service")
ROOT = Path(__file__).resolve().parents[2] if modal.is_local() else Path(".")
ASSETS = ROOT / "avatar-assets"
SCRIPT = "/work/render_audience_scenes.py"
INPUTS = "/renders/audiences-inputs"
LOCAL_INPUTS = {"polyhaven": ASSETS / "assets" / "third_party" / "polyhaven",
                "screens": ASSETS / "renders" / "marketing" / "audiences" / "screens"}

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
    .add_local_file(ASSETS / "scripts" / "blender" / "export" / "render_audience_scenes.py", SCRIPT)
)
encode_image = modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg")

# soften_floor() from tools/design/publish_landing_v5.py, per frame: the shadow catcher leaves a faint
# shadow over the whole floor, which shows the clip's square on the page. Lift alpha by 16 and rescale
# (the stills cut under 8; a hard cut leaves sharp shadow edges on video, where VP9 turns the faintest
# shadow into blotches) and fade
# it to zero over the outer 8% of each edge, as the stills do.
SOFTEN = ("geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
          "a='max(0,alpha(X,Y)-16)*255/239*clip(min(min(X,W-1-X),min(Y,H-1-Y))/(0.08*W),0,1)'")

app = modal.App("avatar-audiences")
RENDERS = modal.Volume.from_name("avatar-renders", create_if_missing=True)


@app.function(image=image, gpu=GPU, cpu=8, memory=32768, timeout=3600, volumes={"/renders": RENDERS})
def render(shot: str, args: list[str], sub: str = "audiences") -> dict:
    """One shot's frames into the volume at <sub>/<shot>/frames."""
    import subprocess
    import time

    out = Path("/renders") / sub
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run = subprocess.run(
        ["blender", "--factory-startup", "--background", "--python-exit-code", "1", "--python", SCRIPT, "--",
         "--props", f"{INPUTS}/polyhaven", "--hdri", f"{INPUTS}/polyhaven/hdri/studio_small_09_1k.hdr",
         "--screens", f"{INPUTS}/screens", "--out", str(out), "--shot", shot, *args],
        capture_output=True, text=True,
    )
    (out / f"{shot}.log").write_text(run.stdout + run.stderr, encoding="utf-8")
    RENDERS.commit()
    frames = len(list((out / shot / "frames").glob("*.png")))
    device = [line for line in run.stdout.splitlines() if "OptiX" in line or "CUDA" in line][:2]
    return {"shot": shot, "exit": run.returncode, "seconds": round(time.time() - started, 1), "frames": frames,
            "device": device, "tail": (run.stdout + run.stderr)[-1200:] if run.returncode else ""}


@app.function(image=encode_image, cpu=8, memory=8192, timeout=1800, volumes={"/renders": RENDERS})
def encode(width: int = 800, crf: int = 34) -> dict:
    """audiences/<shot>/frames -> audiences/web/<shot>.webm (VP9 with alpha, seamless loop)."""
    import subprocess

    base = Path("/renders") / "audiences"
    web = base / "web"
    web.mkdir(parents=True, exist_ok=True)
    sizes, logs = {}, []
    for shot in SHOTS:
        frames = base / shot / "frames"
        if not frames.exists():
            logs.append(f"{shot}: no frames")
            continue
        dst = web / f"{shot}.webm"
        run = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-framerate", "24", "-i", str(frames / "%04d.png"),
             "-vf", f"format=rgba,{SOFTEN},scale={width}:-2:flags=lanczos", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
             "-b:v", "0", "-crf", str(crf), "-row-mt", "1", "-deadline", "good", "-auto-alt-ref", "0",
             "-an", str(dst)], capture_output=True, text=True)
        logs.append(f"{shot}: exit {run.returncode} {run.stderr[-400:]}")
        if dst.exists():
            sizes[shot] = dst.stat().st_size
    RENDERS.commit()
    return {"sizes": sizes, "log": "\n".join(logs)}


@app.local_entrypoint()
def pilot(shot: str = "education", args: str = "--samples 64 --size 1000x1000 --frames 2"):
    """Two frames of one shot, to price the full run before it starts."""
    print("AUD_PILOT", render.remote(shot, args.split(), "audiences-pilot"), flush=True)


@app.local_entrypoint()
def start(args: str = "--samples 64 --size 1000x1000 --frames 120", only: str = "", wait: bool = False):
    """Spawns the four close-ups in parallel and returns; with --detach they run on without this PC."""
    calls = {s: render.spawn(s, args.split()) for s in (only.split(",") if only else SHOTS)}
    for s, call in calls.items():
        print("AUD_SPAWNED", s, call.object_id, flush=True)
    if wait:
        for s, call in calls.items():
            print("AUD_DONE", call.get(), flush=True)


@app.local_entrypoint()
def web():
    result = encode.remote()
    print("AUD_WEB", result["sizes"])
    print(result["log"])


def upload_inputs(tries: int = 6):
    """Copies the render inputs into the volume, one file per request, skipping ones already there."""
    import time

    vol = modal.Volume.from_name("avatar-renders", create_if_missing=True)
    have = {}
    for attempt in range(tries):
        try:
            have = {e.path: e.size for e in vol.listdir("audiences-inputs", recursive=True)}
            break
        except modal.exception.NotFoundError:
            break
        except Exception as e:  # noqa: BLE001 - flaky link: retry the listing too
            print("listing failed, retrying:", e, flush=True)
            time.sleep(3 * (attempt + 1))
    files = [(f, f"audiences-inputs/{name}/{f.relative_to(src).as_posix()}")
             for name, src in LOCAL_INPUTS.items() for f in sorted(src.rglob("*")) if f.is_file()]
    sent = skipped = 0
    for local, remote in files:
        if have.get(remote) == local.stat().st_size:
            skipped += 1
            continue
        for attempt in range(tries):
            try:
                with vol.batch_upload(force=True) as batch:
                    batch.put_file(str(local), remote)
                sent += 1
                break
            except Exception as e:  # noqa: BLE001
                print(f"retry {attempt + 1} {remote}: {e}", flush=True)
                time.sleep(3 * (attempt + 1))
        else:
            raise SystemExit(f"gave up on {remote}; run again to resume")
    print(f"AUD_INPUTS {len(files)} files: {sent} sent, {skipped} already there", flush=True)


if __name__ == "__main__":
    upload_inputs()
