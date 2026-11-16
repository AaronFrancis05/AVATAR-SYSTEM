"""2D lip-sync (MuseTalk 1.5) on a Modal GPU: re-voices a short clip of a real face with new audio.

    cd infra/modal
    PYTHONUTF8=1 uv run modal run musetalk_app.py::lipsync --video <clip.mp4> --audio en=<a.wav>,lg=<b.wav> \
        [--out <dir>]

Writes <out>/<video stem>_<name>.mp4 per audio file (default out: avatar-assets/renders/lipsync2d).

Consent: only footage whose subject agreed to it being processed here. Aaron's own video is covered
by his consent of 2026-11-13 (MEMORY.md). The footage and outputs stay out of git (.gitignore).

MuseTalk is pinned to one commit; it needs Python 3.10, torch 2.0.1 (CUDA 11.8) and OpenMMLab 2.x,
so it cannot share the Blender image. Licences: MuseTalk code MIT, weights "any purpose, even
commercially" (model card); helper models carry their own: whisper-tiny (MIT), sd-vae-ft-mse
(MIT), DWPose (Apache-2.0), S3FD and face-parse-bisent (MIT repos). Check each before any use
beyond this test. LatentSync's SyncNet is for training only and is not downloaded.
"""
import os
from pathlib import Path

import modal

MUSETALK_COMMIT = "0a89dec45a0192b824e3cf4daf96c239440c5ed8"  # main on 2025-09-26
GPU = os.environ.get("AVATAR_MODAL_GPU", "L40S")
ROOT = "/MuseTalk"
REPO = Path(__file__).resolve().parents[2] if modal.is_local() else Path(".")

TORCH_INDEX = "https://download.pytorch.org/whl/cu118"
MMCV_INDEX = "https://download.openmmlab.com/mmcv/dist/cu118/torch2.0/index.html"

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0", "build-essential", "curl")
    .pip_install("torch==2.0.1", "torchvision==0.15.2", "torchaudio==2.0.2", index_url=TORCH_INDEX)
    .run_commands(
        f"git clone https://github.com/TMElyralab/MuseTalk.git {ROOT}",
        f"cd {ROOT} && git checkout {MUSETALK_COMMIT}",
    )
    # requirements.txt minus TensorFlow, TensorBoard and Gradio, which only training and the web
    # demo import; numpy stays at 1.23.5 for the OpenMMLab wheels.
    .pip_install(
        "diffusers==0.30.2", "accelerate==0.28.0", "numpy==1.23.5", "opencv-python==4.9.0.80",
        "soundfile==0.12.1", "transformers==4.39.2", "huggingface_hub==0.30.2", "librosa==0.11.0",
        "einops==0.8.1", "gdown", "requests", "imageio[ffmpeg]", "omegaconf", "ffmpeg-python",
        "moviepy", "pyyaml",
    )
    .pip_install("mmengine==0.10.7", "mmcv==2.0.1", find_links=MMCV_INDEX)
    # chumpy and xtcocotools (pulled in by mmpose) build from source and need numpy at build time.
    .run_commands(
        "pip install cython setuptools wheel",
        "pip install --no-build-isolation chumpy==0.70 xtcocotools",
        "pip install mmdet==3.1.0 mmpose==1.1.0",
    )
    # Weights, at the paths the pinned code expects (download_weights.sh, without v1.0 and SyncNet).
    .run_commands(
        f"cd {ROOT} && mkdir -p models/musetalkV15 models/dwpose models/face-parse-bisent models/sd-vae models/whisper",
        f"cd {ROOT} && huggingface-cli download TMElyralab/MuseTalk --local-dir models"
        " --include musetalkV15/musetalk.json musetalkV15/unet.pth",
        f"cd {ROOT} && huggingface-cli download stabilityai/sd-vae-ft-mse --local-dir models/sd-vae"
        " --include config.json diffusion_pytorch_model.bin",
        f"cd {ROOT} && huggingface-cli download openai/whisper-tiny --local-dir models/whisper"
        " --include config.json pytorch_model.bin preprocessor_config.json",
        f"cd {ROOT} && huggingface-cli download yzd-v/DWPose --local-dir models/dwpose --include dw-ll_ucoco_384.pth",
        f"cd {ROOT} && gdown 154JgKpzCPW82qINcVieuPH3fZ2e0P812 -O models/face-parse-bisent/79999_iter.pth",
        f"cd {ROOT} && curl -fL https://download.pytorch.org/models/resnet18-5c106cde.pth"
        " -o models/face-parse-bisent/resnet18-5c106cde.pth",
    )
    # Importing preprocessing builds DWPose and the S3FD face detector, which downloads its weights
    # on first use: do it here so the image caches them and a broken install fails before any GPU run.
    .run_commands(f"cd {ROOT} && python -c 'import musetalk.utils.preprocessing; print(\"imports ok\")'")
)

app = modal.App("avatar-musetalk", image=image)


@app.function(gpu=GPU, cpu=8, memory=32768, timeout=3600)
def run_musetalk(video: bytes, audios: dict) -> dict:
    """Lip-sync one video to each audio; returns {name: mp4 bytes} plus the log under "_log"."""
    import subprocess
    import time

    import yaml

    work = Path("/tmp/job")
    (work / "in").mkdir(parents=True, exist_ok=True)
    video_path = work / "in" / "face.mp4"
    video_path.write_bytes(video)
    tasks = {}
    for i, (name, wav) in enumerate(audios.items()):
        audio_path = work / "in" / f"{name}.wav"
        audio_path.write_bytes(wav)
        tasks[f"task_{i}"] = {"video_path": str(video_path), "audio_path": str(audio_path),
                              "result_name": f"face_{name}.mp4"}
    config = work / "tasks.yaml"
    config.write_text(yaml.safe_dump(tasks))
    out_dir = work / "out"

    cmd = ["python", "-m", "scripts.inference", "--inference_config", str(config),
           "--result_dir", str(out_dir), "--version", "v15",
           "--unet_model_path", "models/musetalkV15/unet.pth",
           "--unet_config", "models/musetalkV15/musetalk.json", "--use_float16",
           # Find the face once and reuse it for every audio (v1.5 fixes bbox_shift at 0 itself).
           "--saved_coord", "--use_saved_coord"]
    start = time.time()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    elapsed = time.time() - start
    log = f"exit {proc.returncode} in {elapsed:.1f} s\n{proc.stdout[-6000:]}\n--- stderr\n{proc.stderr[-6000:]}"
    results = {"_log": log.encode()}
    for name in audios:
        mp4 = out_dir / "v15" / f"face_{name}.mp4"
        if mp4.exists():
            results[name] = mp4.read_bytes()
    return results


@app.local_entrypoint()
def lipsync(video: str, audio: str, out: str = ""):
    video_path = Path(video)
    audios = {}
    for item in audio.split(","):
        name, path = item.split("=", 1)
        audios[name.strip()] = Path(path.strip()).read_bytes()
    out_dir = Path(out) if out else REPO / "avatar-assets" / "renders" / "lipsync2d"
    out_dir.mkdir(parents=True, exist_ok=True)

    results = run_musetalk.remote(video_path.read_bytes(), audios)
    log = results.pop("_log").decode()
    (out_dir / f"{video_path.stem}.musetalk.log").write_text(log, encoding="utf-8")
    print(log.splitlines()[0])
    for name, data in results.items():
        target = out_dir / f"{video_path.stem}_{name}.mp4"
        target.write_bytes(data)
        print(f"wrote {target} ({len(data) / 1e6:.2f} MB)")
    missing = sorted(set(audios) - set(results))
    if missing:
        raise SystemExit(f"no output for {missing}; see {out_dir / (video_path.stem + '.musetalk.log')}")
