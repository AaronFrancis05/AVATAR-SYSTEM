"""M6 sign previews (scenes/sign_preview_SC04.py) on a Modal GPU, one container per clip.

    cd infra/modal
    PYTHONUTF8=1 uv run modal run sign_app.py                       # every .npz in assets/motion/sign
    PYTHONUTF8=1 uv run modal run sign_app.py --only SIGN-SA-wlasl-00663 --aspects 16x9,9x16,1x1
    uv run modal volume get avatar-renders sign <dir>

Uploads the Blender scripts, the SMPL-X template .blend (build_smplx_template.py) and the sign .npz
files only. Template and sign files are non-commercial research material (LICENSES.yaml
SMPLX-TEMPLATE, SIGN-SIGNAVATARS): they go to this private workspace's container and volume for
internal review previews, never into the repo or a public page. Output: avatar-renders volume,
sign/<clip>_<aspect>.mp4 and sign/<clip>.json (the M6 hand check, skipped joints, timings).
"""
from pathlib import Path

import modal

BLENDER_VERSION = "5.1.2"
BLENDER_URL = (f"https://download.blender.org/release/Blender{BLENDER_VERSION.rsplit('.', 1)[0]}/"
               f"blender-{BLENDER_VERSION}-linux-x64.tar.xz")
ASSETS = Path(__file__).resolve().parents[2] / "avatar-assets" if modal.is_local() else Path("/work")
TEMPLATE = "assets/avatars/SMPLX_template/SMPLX_template.blend"
SIGN = "assets/motion/sign"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("wget", "xz-utils", "ffmpeg", "libx11-6", "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1",
                 "libxkbcommon0", "libsm6", "libice6", "libgl1", "libegl1", "libglvnd0", "libgles2",
                 "libvulkan1", "libwayland-client0", "libwayland-egl1", "libdecor-0-0", "libtbb12")
    .run_commands(f"wget -q {BLENDER_URL} -O /tmp/blender.tar.xz",
                  "mkdir -p /opt/blender && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1",
                  "rm /tmp/blender.tar.xz", "ln -s /opt/blender/blender /usr/local/bin/blender")
    .env({"NVIDIA_DRIVER_CAPABILITIES": "all"})
    .add_local_dir(ASSETS / "scripts" / "blender", "/work/scripts/blender", ignore=["**/__pycache__"])
    .add_local_file(ASSETS / TEMPLATE, f"/work/{TEMPLATE}")
    .add_local_dir(ASSETS / SIGN, f"/work/{SIGN}", ignore=["*.md"])
)

app = modal.App("avatar-sign")
RENDERS = modal.Volume.from_name("avatar-renders", create_if_missing=True)


@app.function(image=image, gpu=["L40S", "L4", "A10G"], region="eu", cpu=8, memory=16384, timeout=3600,
              volumes={"/renders": RENDERS}, max_containers=3)
def render(clip: str, aspects: str, samples: int, scale: int) -> dict:
    import json
    import subprocess
    import time

    out = Path("/renders/sign")
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    run = subprocess.run(["blender", f"/work/{TEMPLATE}", "--background", "--python-exit-code", "1",
                          "--python", "/work/scripts/blender/scenes/sign_preview_SC04.py", "--",
                          "--motion", f"/work/{SIGN}/{clip}.npz", "--out", str(out / clip), "--aspects", aspects,
                          "--samples", str(samples), "--scale", str(scale)], capture_output=True, text=True)
    (out / f"{clip}.log").write_text(run.stdout + run.stderr, encoding="utf-8")
    RENDERS.commit()
    report = out / f"{clip}.json"
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True)
    return {"clip": clip, "exit": run.returncode, "seconds": round(time.time() - started, 1), "gpu": gpu.stdout.strip(),
            "report": json.loads(report.read_text()) if report.exists() else (run.stdout + run.stderr)[-1500:]}


@app.local_entrypoint()
def main(only: str = "", aspects: str = "16x9", samples: int = 16, scale: int = 100):
    import json

    clips = [p.stem for p in sorted((ASSETS / SIGN).glob("*.npz"))]
    if only:
        clips = [c for c in clips if c in only.split(",")]
    if not clips:
        raise SystemExit(f"no sign files in {ASSETS / SIGN}")
    for result in render.starmap([(c, aspects, samples, scale) for c in clips]):
        print(json.dumps(result), flush=True)
