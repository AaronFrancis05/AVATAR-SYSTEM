"""Luganda and Swahili speech on our own GPU, for the live agent (ADR 0004; FR-VOC-01, FR-RTS-02).

    cd infra/modal
    PYTHONUTF8=1 uv run modal deploy voice_app.py            # prints the endpoint URL
    PYTHONUTF8=1 uv run modal app stop avatar-voice --yes    # stop it

Wake on call (Aaron, 2026-11-25): nothing runs between calls. When a Luganda or Swahili call
starts, the agent asks /ready, which starts a container; until it answers, the agent uses
Sunbird's API (sunbird.py). The container shuts down after 5 idle minutes. An always-on GPU
(~$1,600 a month) was turned down as too expensive.

One container on one L40S serves both models, behind the bearer token VOICE_TOKEN (.env.local):

- GET  /ready  -> {"ready": true} (only a running container can answer, so this also wakes one)
- POST /speak  {"text", "speaker", "seed"?} -> raw 16-bit mono PCM at 24 kHz, streamed as Orpheus
  generates it (header x-sample-rate), so playback can start after the first ~50 ms of sound.
- POST /hear   WAV body, ?language=lg|sw|en -> {"text", "seconds"}

Boot time: vLLM's compile cache is kept on the Volume `avatar-voice-cache` so it is not rebuilt
on every boot. AVATAR_VOICE_SNAPSHOT=1 at deploy also takes a GPU memory snapshot (Modal
experimental) to restore a loaded container instead of loading it.

Region: EU by default, since callers' audio is personal data. AVATAR_MODAL_REGION=any lifts it, for
synthetic test clips only, when EU GPUs are short (2026-11-24 and 25: no L40S in the EU for 10+
minutes). Keeps nothing it is sent. Cost while running (2026-11): L40S about $1.95/h, times 1.15
in the EU.

Licences: Orpheus fine-tune Apache-2.0 (Llama 3.2 Community License terms apply, ADR 0004),
faster-whisper fine-tune Apache-2.0, SNAC MIT.
"""
import os
import time
from pathlib import Path

import modal

REGION = None if os.environ.get("AVATAR_MODAL_REGION", "eu") == "any" else os.environ.get("AVATAR_MODAL_REGION", "eu")
SNAPSHOT = os.environ.get("AVATAR_VOICE_SNAPSHOT") == "1"
IDLE_S = 300
MODEL = "Sunbird/orpheus-3b-tts-multilingual"
MODEL_REVISION = "main"
WHISPER = "Sunbird/faster-whisper-51-african-languages"
# The fine-tune reuses Whisper's language slots: pass these codes, never auto-detect (model card).
WHISPER_CODES = {"lg": "sd", "sw": "sw", "en": "en"}
REPO = Path(__file__).resolve().parents[2] if modal.is_local() else Path(".")


def _local_env(name: str) -> str:
    for line in (REPO / ".env.local").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    raise SystemExit(f"{name} is not in .env.local")


secrets = modal.Secret.from_dict({"VOICE_TOKEN": _local_env("VOICE_TOKEN")} if modal.is_local() else {})
hf_secret = modal.Secret.from_dict({"HF_TOKEN": _local_env("HF_TOKEN")} if modal.is_local() else {})
cache = modal.Volume.from_name("avatar-voice-cache", create_if_missing=True)

SITE = "/usr/local/lib/python3.12/site-packages/nvidia"
image = (
    modal.Image.debian_slim(python_version="3.12")
    # transformers 5 breaks vLLM 0.11.0's tokenizer wrapper (all_special_tokens_extended, 2026-11-24).
    # faster-whisper's CTranslate2 uses the CUDA 12 and cuDNN 9 libraries vLLM's torch brings.
    .pip_install("vllm==0.11.0", "transformers==4.57.1", "snac==1.2.1", "faster-whisper==1.2.0",
                 "fastapi[standard]==0.115.12")
    .env({"HF_HOME": "/models", "LD_LIBRARY_PATH": f"{SITE}/cublas/lib:{SITE}/cudnn/lib",
          "VLLM_CACHE_ROOT": "/cache/vllm",
          # In-process engine: a snapshot cannot hold vLLM's separate engine process.
          "VLLM_ENABLE_V1_MULTIPROCESSING": "0"})
    # Plain HTTP downloads: the xet path stalled at the 6 GB weights file for 30+ minutes (2026-11-25).
    .env({"HF_HUB_DISABLE_XET": "1"})
    .run_commands(f"hf download {MODEL} --revision {MODEL_REVISION}", "hf download hubertsiuzdak/snac_24khz",
                  f"hf download {WHISPER}", secrets=[hf_secret])
    .env({"HF_HUB_OFFLINE": "1"})  # the models are in the image; no token at run time
)
app = modal.App("avatar-voice")

END_OF_TEXT, START_OF_SPEECH, END_OF_SPEECH = 128009, 128257, 128258
START_OF_HUMAN, END_OF_HUMAN = 128259, 128260
AUDIO_LO, AUDIO_HI = 128266, 128266 + 7 * 4096
SAMPLE_RATE = 24000
# Decode in windows of frames. SNAC needs neighbouring frames for clean edges, so each window is
# decoded with up to 4 frames of the previous one as context and only its new part is sent.
FIRST_FRAMES, STEP_FRAMES, CONTEXT_FRAMES = 4, 16, 4
SAMPLES_PER_FRAME = 2048  # SNAC 24 kHz: one 7-code frame is 2048 samples (~85 ms)


def _authorised(request) -> bool:
    import hmac

    given = request.headers.get("authorization", "")
    return hmac.compare_digest(given, f"Bearer {os.environ['VOICE_TOKEN']}")


# L40S first; the others when the EU has none (2026-11-25: no EU L40S for 10+ minutes). All have the
# memory bandwidth for Orpheus' ~86 tokens a second; an L4 or A10G does not.
GPUS = ["L40S", "A100-40GB", "H100"]


@app.cls(image=image, gpu=GPUS, region=REGION, secrets=[secrets], volumes={"/cache": cache}, timeout=600,
         scaledown_window=IDLE_S, max_containers=1, enable_memory_snapshot=SNAPSHOT,
         experimental_options={"enable_gpu_snapshot": True} if SNAPSHOT else None)
@modal.concurrent(max_inputs=8)
class Voice:
    @modal.enter(snap=SNAPSHOT)
    def load(self):
        import threading

        import torch
        from faster_whisper import WhisperModel
        from snac import SNAC
        from transformers import AutoTokenizer
        from vllm import AsyncEngineArgs, AsyncLLMEngine

        began = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=MODEL_REVISION)
        # 0.75 of the GPU for Orpheus leaves room for Whisper (about 3 GB) and SNAC.
        self.engine = AsyncLLMEngine.from_engine_args(AsyncEngineArgs(
            model=MODEL, revision=MODEL_REVISION, dtype="bfloat16", max_model_len=4096,
            gpu_memory_utilization=0.75))
        self.snac = SNAC.from_pretrained("hubertsiuzdak/snac_24khz").to("cuda").eval()
        self.whisper = WhisperModel(WHISPER, device="cuda", compute_type="float16")
        self.hearing_lock = threading.Lock()  # one transcription at a time on the GPU
        self.torch = torch
        print(f"loaded in {time.perf_counter() - began:.1f}s (snapshot {'on' if SNAPSHOT else 'off'})", flush=True)

    @modal.enter(snap=False)
    async def started(self):
        # Warm both models before /ready answers: a fresh container's first transcription took
        # 12.7 s and its first sentence 2.1 s to first audio, against 0.4 s and 0.65 s after (2026-11-25).
        import numpy as np

        began = time.perf_counter()
        async for _ in self._stream("Oli otya?", "salt_lug_0001", 7):
            pass
        silence = np.zeros(16000, dtype=np.int16).tobytes()
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(silence)
        self._hear(buf.getvalue(), "lg")
        print(f"container ready (warm-up {time.perf_counter() - began:.1f}s)", flush=True)

    # speech

    def _pcm(self, codes: list[int]) -> bytes:
        """SNAC codes (7 per frame, offset to 0..7*4096) to 16-bit PCM bytes."""
        torch = self.torch
        l1, l2, l3 = [], [], []
        for i in range(len(codes) // 7):
            c = codes[7 * i: 7 * i + 7]
            l1.append(c[0]); l2.append(c[1] - 4096); l3 += [c[2] - 2 * 4096, c[3] - 3 * 4096]
            l2.append(c[4] - 4 * 4096); l3 += [c[5] - 5 * 4096, c[6] - 6 * 4096]
        clamp = lambda v: torch.tensor([max(0, min(4095, x)) for x in v], device="cuda").unsqueeze(0)
        with torch.inference_mode():
            audio = self.snac.decode([clamp(l1), clamp(l2), clamp(l3)]).squeeze()
        return (audio.clamp(-1, 1) * 32767).to(torch.int16).cpu().numpy().tobytes()

    def _window(self, codes: list[int], start: int, end: int) -> bytes:
        ctx = min(CONTEXT_FRAMES, start)
        pcm = self._pcm(codes[7 * (start - ctx): 7 * end])
        return pcm[ctx * SAMPLES_PER_FRAME * 2:]

    async def _stream(self, text: str, speaker: str, seed: int):
        import uuid

        from vllm import SamplingParams

        # Cap the sound to about 3x a normal reading of the text: Orpheus sometimes does not stop, and a
        # 44-character sentence ran to the 2,400-token limit (26 s, 2026-11-25). Normal speech is
        # about 6 tokens per character.
        params = SamplingParams(temperature=0.6, top_p=0.95, repetition_penalty=1.1,
                                max_tokens=min(2400, 300 + 12 * len(text)),
                                stop_token_ids=[END_OF_SPEECH], skip_special_tokens=False, seed=seed)
        prompt = ([START_OF_HUMAN] + self.tokenizer.encode(f"{speaker}: {text}", add_special_tokens=True)
                  + [END_OF_TEXT, END_OF_HUMAN])
        sent = 0  # frames already sent
        frames: list[int] = []
        began = time.perf_counter()
        first = None
        async for out in self.engine.generate({"prompt_token_ids": prompt}, params, uuid.uuid4().hex):
            tokens = list(out.outputs[0].token_ids)
            if START_OF_SPEECH in tokens:
                tokens = tokens[len(tokens) - tokens[::-1].index(START_OF_SPEECH):]
            frames = [t - AUDIO_LO for t in tokens if AUDIO_LO <= t < AUDIO_HI]
            ready = len(frames) // 7
            if ready - sent >= (FIRST_FRAMES if sent == 0 else STEP_FRAMES):
                yield self._window(frames, sent, ready)
                sent = ready
                first = first or time.perf_counter() - began
        ready = len(frames) // 7
        if ready > sent:
            yield self._window(frames, sent, ready)
        # Lengths and times only, never the text.
        print(f"speech {len(text)} chars: first audio {first or 0:.2f}s, all {time.perf_counter() - began:.2f}s,"
              f" {ready * SAMPLES_PER_FRAME / SAMPLE_RATE:.1f}s of sound", flush=True)

    # hearing

    def _hear(self, wav: bytes, language: str) -> dict:
        import io
        import wave

        import numpy as np

        # Decode here: faster-whisper 1.2.0's own decoder breaks on av 19 (metadata_errors, 2026-11-24).
        with wave.open(io.BytesIO(wav)) as w:
            rate, channels = w.getframerate(), w.getnchannels()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, channels).mean(axis=1)
        samples = np.interp(np.arange(int(len(pcm) * 16000 / rate)) * rate / 16000, np.arange(len(pcm)),
                            pcm).astype(np.float32) / 32768.0
        began = time.perf_counter()
        with self.hearing_lock:
            segments, _ = self.whisper.transcribe(samples, language=WHISPER_CODES[language], task="transcribe",
                                                  beam_size=1, vad_filter=False, condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments)
        seconds = time.perf_counter() - began
        print(f"hearing {len(samples) / 16000:.1f}s of {language}: {seconds:.2f}s", flush=True)
        return {"text": text, "seconds": seconds}

    @modal.asgi_app()
    def web(self):
        import asyncio

        from fastapi import FastAPI, HTTPException, Request
        from fastapi.responses import StreamingResponse

        api = FastAPI()

        @api.get("/ready")
        async def ready(request: Request):
            if not _authorised(request):
                raise HTTPException(401)
            return {"ready": True}

        @api.post("/speak")
        async def speak(request: Request):
            if not _authorised(request):
                raise HTTPException(401)
            body = await request.json()
            text, speaker = str(body.get("text", "")).strip(), str(body.get("speaker", "")).strip()
            if not text or not speaker or len(text) > 600:
                raise HTTPException(400, "text (1 to 600 characters) and speaker are required")
            return StreamingResponse(self._stream(text, speaker, int(body.get("seed", 7))),
                                     media_type="audio/pcm", headers={"x-sample-rate": str(SAMPLE_RATE)})

        @api.post("/hear")
        async def hear(request: Request, language: str):
            if not _authorised(request):
                raise HTTPException(401)
            if language not in WHISPER_CODES:
                raise HTTPException(400, "language must be lg, sw or en")
            wav = await request.body()
            if not wav or len(wav) > 10_000_000:
                raise HTTPException(400, "a WAV body up to 10 MB is required")
            return await asyncio.to_thread(self._hear, wav, language)

        return api
