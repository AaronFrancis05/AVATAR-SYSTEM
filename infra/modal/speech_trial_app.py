"""Self-hosted Luganda and Swahili speech: a timing trial of Sunbird's Orpheus-3B on a Modal GPU.

    cd infra/modal
    PYTHONUTF8=1 uv run modal run speech_trial_app.py::main [--rounds 3] [--out <dir>]
    PYTHONUTF8=1 uv run modal run speech_trial_app.py::hearing --audio <dir of lg_*.wav, sw_*.wav>

`hearing` times Sunbird's faster-whisper (Whisper large-v3 fine-tune, 51 African languages, Apache-2.0,
gated: needs HF_TOKEN in .env.local, used only to download it at image build) on whole utterances,
as the agent sends them after the VAD. Sunbird's hosted API took 1 to 5 s, sometimes timing out.

Measures, per sentence: time to first audio (the first 4 SNAC frames, about 50 ms of sound, decoded)
with streamed generation, total synthesis time, audio length and real-time factor. Sunbird's hosted
API took a median 15 s to first audio for these replies (LiveKit Cloud, 2026-11-24), because it
voices whole sentences and does not stream. Writes the WAVs to <out> (default
avatar-assets/renders/speech_trial, git-ignored) for listening.

Measurement only, decided by Aaron 2026-11-24: nothing here serves a user. The voices are Sunbird's
recorded speakers; serving them from our own GPU waits on Sunbird's permission (the Sunbird/tts
dataset states no licence). Licences: model Apache-2.0 on the card, fine-tuned from Orpheus-3B,
which is built on Llama-3.2-3B-Instruct (Llama 3.2 Community License terms likely apply); SNAC MIT.

Orpheus emits 7 tokens per 12 ms frame, about 86 tokens a second of speech, so it needs a GPU with
memory bandwidth for that on a 3B model: L40S (an L4 tops out near 45 tokens a second).
The container shuts down 2 minutes after the last call.
"""
import os
import time
from pathlib import Path

import modal

GPU = os.environ.get("AVATAR_MODAL_GPU", "L40S")
# EU by default. AVATAR_MODAL_REGION=any lifts it for synthetic test clips when EU GPUs are short
# (2026-11-24: neither an L40S nor an L4 was scheduled in the EU within 8 to 16 minutes).
REGION = None if os.environ.get("AVATAR_MODAL_REGION", "eu") == "any" else os.environ.get("AVATAR_MODAL_REGION", "eu")
MODEL = "Sunbird/orpheus-3b-tts-multilingual"
MODEL_REVISION = "main"
REPO = Path(__file__).resolve().parents[2] if modal.is_local() else Path(".")

image = (
    modal.Image.debian_slim(python_version="3.12")
    # transformers 5 breaks vLLM 0.11.0's tokenizer wrapper (all_special_tokens_extended, 2026-11-24).
    .pip_install("vllm==0.11.0", "transformers==4.57.1", "snac==1.2.1", "soundfile==0.13.1")
    .env({"HF_HOME": "/models"})
    .run_commands(
        f"hf download {MODEL} --revision {MODEL_REVISION}",
        "hf download hubertsiuzdak/snac_24khz",
    )
)
app = modal.App("avatar-speech-trial", image=image)

WHISPER = "Sunbird/faster-whisper-51-african-languages"
# The fine-tune reuses Whisper's language slots: pass these codes, never auto-detect (model card).
WHISPER_CODES = {"lg": "sd", "sw": "sw", "en": "en"}


def _hf_token() -> str:
    for line in (REPO / ".env.local").read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "HF_TOKEN":
            return value.strip().strip('"').strip("'")
    raise SystemExit("HF_TOKEN is not in .env.local")


hf_secret = modal.Secret.from_dict({"HF_TOKEN": _hf_token()} if modal.is_local() else {})
SITE = "/usr/local/lib/python3.12/site-packages/nvidia"
hearing_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("faster-whisper==1.2.0", "huggingface_hub==0.35.3", "nvidia-cublas-cu12==12.4.5.8",
                 "nvidia-cudnn-cu12==9.1.0.70")
    .env({"HF_HOME": "/models", "LD_LIBRARY_PATH": f"{SITE}/cublas/lib:{SITE}/cudnn/lib"})
    .run_commands(f"hf download {WHISPER}", secrets=[hf_secret])
    .env({"HF_HUB_OFFLINE": "1"})  # the model is in the image; no token at run time
)

# Replies the agent spoke in today's gatebot runs (LLM output, unchecked by a native speaker), so the
# lengths match real turns: 22 to 91 characters.
CASES = [
    ("lg", "salt_lug_0001", "Oli otya? Nkuyambe ntya leero?"),
    ("lg", "salt_lug_0001", "Katonda akuwe obulamu."),
    ("lg", "salt_lug_0001", "Olunaku lumu nzeeko ku ssawa 8:00 okutuuka ku 5:00 ez'olw'okusooka."),
    ("lg", "salt_lug_0001", "Nnyamba, olaba ng'okulabirako okuva ku ssawa 8:00 ez'okutandika okutuuka ku 5:00 ez'omugga."),
    ("sw", "waxal_swa_0006", "Karibu! Nikusaidie vipi leo?"),
    ("sw", "waxal_swa_0006", "Unaweza kuniuliza maswali kuhusu muda wa kufunguliwa au huduma zetu."),
    ("sw", "waxal_swa_0006", "Niko hapa kujibu maswali yako kuhusu saa za kufunguliwa na huduma."),
]

END_OF_TEXT, START_OF_SPEECH, END_OF_SPEECH = 128009, 128257, 128258
START_OF_HUMAN, END_OF_HUMAN = 128259, 128260
AUDIO_LO, AUDIO_HI = 128266, 128266 + 7 * 4096
FIRST_FRAMES = 4  # audio to have in hand before playback can start (~48 ms)


@app.cls(gpu=GPU, region=REGION, timeout=1800, scaledown_window=120)
class Speech:
    @modal.enter()
    def load(self):
        import torch
        from snac import SNAC
        from transformers import AutoTokenizer
        from vllm import AsyncEngineArgs, AsyncLLMEngine

        began = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=MODEL_REVISION)
        self.engine = AsyncLLMEngine.from_engine_args(AsyncEngineArgs(
            model=MODEL, revision=MODEL_REVISION, dtype="bfloat16", max_model_len=4096,
            gpu_memory_utilization=0.85))
        self.snac = SNAC.from_pretrained("hubertsiuzdak/snac_24khz").to("cuda").eval()
        self.torch = torch
        self.load_s = time.perf_counter() - began

    def _decode(self, codes):
        """SNAC codes (7 per frame, already offset to 0..7*4096) to 24 kHz float samples."""
        torch = self.torch
        l1, l2, l3 = [], [], []
        for i in range(len(codes) // 7):
            c = codes[7 * i: 7 * i + 7]
            l1.append(c[0]); l2.append(c[1] - 4096); l3 += [c[2] - 2 * 4096, c[3] - 3 * 4096]
            l2.append(c[4] - 4 * 4096); l3 += [c[5] - 5 * 4096, c[6] - 6 * 4096]
        clamp = lambda v: torch.tensor([max(0, min(4095, x)) for x in v], device="cuda").unsqueeze(0)
        with torch.inference_mode():
            return self.snac.decode([clamp(l1), clamp(l2), clamp(l3)]).squeeze().float().cpu().numpy()

    @modal.method()
    async def speak(self, text: str, speaker: str, seed: int = 7) -> dict:
        import io
        import uuid

        import soundfile as sf
        from vllm import SamplingParams

        params = SamplingParams(temperature=0.6, top_p=0.95, repetition_penalty=1.1, max_tokens=2400,
                                stop_token_ids=[END_OF_SPEECH], skip_special_tokens=False, seed=seed)
        prompt = ([START_OF_HUMAN] + self.tokenizer.encode(f"{speaker}: {text}", add_special_tokens=True)
                  + [END_OF_TEXT, END_OF_HUMAN])
        began = time.perf_counter()
        first_audio, tokens = None, []
        async for out in self.engine.generate({"prompt_token_ids": prompt}, params, uuid.uuid4().hex):
            tokens = list(out.outputs[0].token_ids)
            if first_audio is None:
                codes = [t - AUDIO_LO for t in tokens if AUDIO_LO <= t < AUDIO_HI]
                if len(codes) >= 7 * FIRST_FRAMES:
                    self._decode(codes[: 7 * FIRST_FRAMES])  # what a streaming player would do first
                    first_audio = time.perf_counter() - began
        generated = time.perf_counter() - began
        if START_OF_SPEECH in tokens:
            tokens = tokens[len(tokens) - tokens[::-1].index(START_OF_SPEECH):]
        codes = [t - AUDIO_LO for t in tokens if AUDIO_LO <= t < AUDIO_HI]
        codes = codes[: len(codes) // 7 * 7]
        audio = self._decode(codes) if codes else []
        total = time.perf_counter() - began
        wav = io.BytesIO()
        sf.write(wav, audio, 24000, format="WAV", subtype="PCM_16")
        seconds = len(audio) / 24000
        return {"chars": len(text), "first_audio_s": first_audio, "generate_s": generated, "total_s": total,
                "audio_s": seconds, "rtf": total / seconds if seconds else None, "tokens": len(tokens),
                "load_s": self.load_s, "gpu": GPU, "wav": wav.getvalue()}


@app.cls(gpu=GPU, region=REGION, timeout=1800, scaledown_window=120, image=hearing_image)
class Hearing:
    @modal.enter()
    def load(self):
        from faster_whisper import WhisperModel

        began = time.perf_counter()
        self.model = WhisperModel(WHISPER, device="cuda", compute_type="float16")
        self.load_s = time.perf_counter() - began

    @modal.method()
    def hear(self, wav: bytes, language: str, beam: int = 1) -> dict:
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
        segments, _ = self.model.transcribe(samples, language=WHISPER_CODES[language], task="transcribe",
                                            beam_size=beam, vad_filter=False, condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments)
        return {"text": text, "seconds": time.perf_counter() - began, "load_s": self.load_s}


@app.local_entrypoint()
def hearing(audio: str, beams: str = "1,5"):
    """Each <lang>_<name>.wav in `audio`, with its expected text in <lang>_<name>.txt if present."""
    import statistics
    import wave

    files = sorted(Path(audio).glob("*.wav"))
    model = Hearing()
    started = time.perf_counter()
    first = model.hear.remote(files[0].read_bytes(), files[0].name[:2])
    print(f"cold start and first call {time.perf_counter() - started:.1f} s (model load {first['load_s']:.1f} s on {GPU})")
    for beam in [int(b) for b in beams.split(",")]:
        times = []
        for f in files * 2:
            with wave.open(str(f)) as w:
                length = w.getnframes() / w.getframerate()
            res = model.hear.remote(f.read_bytes(), f.name[:2], beam)
            times.append(res["seconds"])
            ref = f.with_suffix(".txt")
            print(f"beam {beam} {f.name} ({length:.1f} s): {res['seconds']:.2f} s | heard: {res['text']}"
                  + (f" | said: {ref.read_text(encoding='utf-8').strip()}" if ref.exists() else ""), flush=True)
        print(f"beam {beam}: median {statistics.median(times):.2f} s, worst {max(times):.2f} s, {len(times)} clips")


@app.local_entrypoint()
def main(rounds: int = 3, out: str = ""):
    import statistics

    folder = Path(out) if out else REPO / "avatar-assets" / "renders" / "speech_trial"
    folder.mkdir(parents=True, exist_ok=True)
    speech = Speech()
    started = time.perf_counter()
    warm = speech.speak.remote("Oli otya?", "salt_lug_0001")
    print(f"cold start and first call {time.perf_counter() - started:.1f} s (model load {warm['load_s']:.1f} s"
          f" on {warm['gpu']})")
    rows = []
    for r in range(rounds):
        for i, (lang, speaker, text) in enumerate(CASES):
            res = speech.speak.remote(text, speaker, seed=7 + r)
            (folder / f"{i:02d}_{lang}_r{r}.wav").write_bytes(res.pop("wav"))
            rows.append((lang, res))
            print(f"{lang} {res['chars']:3d} chars: first audio {res['first_audio_s'] or 0:.2f} s, all "
                  f"{res['total_s']:.2f} s for {res['audio_s']:.2f} s of speech (RTF {res['rtf'] or 0:.2f})",
                  flush=True)
    for lang in ("lg", "sw"):
        got = [r for g, r in rows if g == lang and r["first_audio_s"]]
        if got:
            print(f"{lang}: first audio median {statistics.median(r['first_audio_s'] for r in got):.2f} s, "
                  f"worst {max(r['first_audio_s'] for r in got):.2f} s; RTF median "
                  f"{statistics.median(r['rtf'] for r in got):.2f}; {len(got)} sentences")
    print(f"WAVs in {folder}")
