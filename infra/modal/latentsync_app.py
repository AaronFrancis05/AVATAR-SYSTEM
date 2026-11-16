"""2D lip-sync for recorded video (LatentSync 1.6) on a Modal GPU.

    cd infra/modal
    PYTHONUTF8=1 uv run modal run latentsync_app.py::lipsync --video <clip.mp4> --audio en=<a.wav>,lg=<b.wav> \
        [--out <dir>] [--steps 20] [--guidance 1.5]

Writes <out>/<video stem>_<name>.latentsync.mp4 per audio file (default out: avatar-assets/renders/lipsync2d).

Why beside MuseTalk (musetalk_app.py): MuseTalk redraws the lower face at 256 px and lost Aaron's
moustache in the first test (2026-11-16). LatentSync 1.6 is trained at 512 px; it is a diffusion
model, slower than real time, so it suits recorded video, not the live loop.

Consent: only footage whose subject agreed to it being processed here (Aaron's own video: consent of
2026-11-13, MEMORY.md). Footage and outputs stay out of git.

Licences: code Apache-2.0 (pinned commit below); weights CreativeML OpenRAIL++ (use restrictions,
commercial use allowed); the face detector is InsightFace `buffalo_l`, which InsightFace releases
for non-commercial research only, so this is an internal test until that model is replaced or
licensed. Whisper tiny (MIT) and sd-vae-ft-mse (MIT) as in MuseTalk.
"""
import os
from pathlib import Path

import modal

LATENTSYNC_COMMIT = "a229c3948406bc2cf6eaf4873e662e70c6a04746"  # main on 2025-06-20
GPU = os.environ.get("AVATAR_MODAL_GPU", "L40S")
ROOT = "/LatentSync"
REPO = Path(__file__).resolve().parents[2] if modal.is_local() else Path(".")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0", "build-essential")
    .run_commands(
        f"git clone https://github.com/bytedance/LatentSync.git {ROOT}",
        f"cd {ROOT} && git checkout {LATENTSYNC_COMMIT}",
    )
    # requirements.txt as pinned, minus Gradio (web demo only). insightface builds from source.
    .pip_install("torch==2.5.1", "torchvision==0.20.1", index_url="https://download.pytorch.org/whl/cu121")
    .pip_install("cython", "numpy==1.26.4")
    .pip_install(
        "diffusers==0.32.2", "transformers==4.48.0", "decord==0.6.0", "accelerate==0.26.1",
        "einops==0.7.0", "omegaconf==2.3.0", "opencv-python==4.9.0.80", "mediapipe==0.10.11",
        "python_speech_features==0.6", "librosa==0.10.1", "scenedetect==0.6.1", "ffmpeg-python==0.2.0",
        "imageio==2.31.1", "imageio-ffmpeg==0.5.1", "lpips==0.1.4", "face-alignment==1.4.1",
        "huggingface-hub==0.30.2", "kornia==0.8.0", "insightface==0.7.3", "onnxruntime-gpu==1.21.0",
        "DeepCache==0.1.1",
        # Not in requirements.txt: insightface pulls the newest scikit-image, built for numpy 2,
        # which fails to import on numpy 1.26 ("numpy.dtype size changed"); 0.24 needs imageio 2.33,
        # above the pinned 2.31.1. 0.22.0 needs numpy>=1.22 and imageio>=2.27, so both pins hold.
        "scikit-image==0.22.0", "numpy==1.26.4",
    )
    .run_commands(
        f"cd {ROOT} && huggingface-cli download ByteDance/LatentSync-1.6 whisper/tiny.pt --local-dir checkpoints",
        f"cd {ROOT} && huggingface-cli download ByteDance/LatentSync-1.6 latentsync_unet.pt --local-dir checkpoints",
        # The pipeline loads this VAE by name at run time; cache it in the image.
        "huggingface-cli download stabilityai/sd-vae-ft-mse config.json diffusion_pytorch_model.safetensors",
        # FaceAnalysis downloads buffalo_l into checkpoints/auxiliary on first use: do it here.
        f"cd {ROOT} && python -c \"from insightface.app import FaceAnalysis; "
        "FaceAnalysis(allowed_modules=['detection', 'landmark_2d_106'], root='checkpoints/auxiliary', "
        "providers=['CPUExecutionProvider']); print('face model ok')\"",
        f"cd {ROOT} && python -c 'import scripts.inference; print(\"imports ok\")'",
    )
)

app = modal.App("avatar-latentsync", image=image)


@app.function(gpu=GPU, cpu=8, memory=32768, timeout=3600)
def run_latentsync(video: bytes, audios: dict, steps: int = 20, guidance: float = 1.5) -> dict:
    """Lip-sync one video to each audio; returns {name: mp4 bytes} plus the log under "_log"."""
    import subprocess
    import time

    work = Path("/tmp/job")
    work.mkdir(parents=True, exist_ok=True)
    video_path = work / "face.mp4"
    video_path.write_bytes(video)
    results, log = {}, []
    for name, wav in audios.items():
        audio_path = work / f"{name}.wav"
        audio_path.write_bytes(wav)
        out_path = work / f"face_{name}.mp4"
        # As the repo's inference.sh: stage-2 512 px config, DeepCache on, the repo's default seed.
        cmd = ["python", "-m", "scripts.inference", "--unet_config_path", "configs/unet/stage2_512.yaml",
               "--inference_ckpt_path", "checkpoints/latentsync_unet.pt",
               "--inference_steps", str(steps), "--guidance_scale", str(guidance), "--enable_deepcache",
               "--video_path", str(video_path), "--audio_path", str(audio_path),
               "--video_out_path", str(out_path)]
        start = time.time()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        log.append(f"== {name}: exit {proc.returncode} in {time.time() - start:.1f} s\n"
                   f"{proc.stdout[-4000:]}\n--- stderr\n{proc.stderr[-4000:]}")
        if out_path.exists():
            results[name] = out_path.read_bytes()
    results["_log"] = "\n".join(log).encode()
    return results


@app.local_entrypoint()
def lipsync(video: str, audio: str, out: str = "", steps: int = 20, guidance: float = 1.5):
    video_path = Path(video)
    audios = {}
    for item in audio.split(","):
        name, path = item.split("=", 1)
        audios[name.strip()] = Path(path.strip()).read_bytes()
    out_dir = Path(out) if out else REPO / "avatar-assets" / "renders" / "lipsync2d"
    out_dir.mkdir(parents=True, exist_ok=True)

    results = run_latentsync.remote(video_path.read_bytes(), audios, steps, guidance)
    log = results.pop("_log").decode()
    log_path = out_dir / f"{video_path.stem}.latentsync.log"
    log_path.write_text(log, encoding="utf-8")
    for line in log.splitlines():
        if line.startswith("== "):
            print(line)
    for name, data in results.items():
        target = out_dir / f"{video_path.stem}_{name}.latentsync.mp4"
        target.write_bytes(data)
        print(f"wrote {target} ({len(data) / 1e6:.2f} MB)")
    missing = sorted(set(audios) - set(results))
    if missing:
        raise SystemExit(f"no output for {missing}; see {log_path}")
