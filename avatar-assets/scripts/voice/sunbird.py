"""Sunbird AI: voices, translation and speech for the lip-sync test (prompt M5).

    python scripts/voice/sunbird.py voices --language lug
    python scripts/voice/sunbird.py translate --to lug --text "Hello."
    python scripts/voice/sunbird.py speak --language lug --text "..." --out renders/lipsync/lg

The key is SUNBIRD_KEY in the environment or in the repo's .env.local; it is never printed.
`speak` writes <out>.wav as 16-bit PCM mono (the lip-sync scripts read that) and <out>.json with
what Sunbird returned, minus the signed URL. Sunbird gives no word or phoneme timing, so the
visemes come from the text (scripts/blender/lib/lipsync.py, from_text).
Docs: https://docs.sunbird.ai/api-reference/speech/text-to-speech.md
"""
import argparse
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path

BASE = "https://api.sunbird.ai"
REPO = Path(__file__).resolve().parents[3]


def key():
    if os.environ.get("SUNBIRD_KEY"):
        return os.environ["SUNBIRD_KEY"].strip()
    env = REPO / ".env.local"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        name, _, value = line.partition("=")
        if name.strip() == "SUNBIRD_KEY":
            return value.strip().strip('"').strip("'")
    sys.exit("SUNBIRD_KEY is not set (environment or .env.local)")


def call(method, path, body=None, raw=False, timeout=600):  # speech queues when busy: 180 s timed out (2026-11-16)
    request = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {key()}", "Content-Type": "application/json", "Accept": "*/*",
                 "User-Agent": "avatar-assets-lipsync-test"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
            return (data, dict(response.headers)) if raw else json.loads(data)
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:400]
        sys.exit(f"Sunbird {method} {path}: HTTP {error.code}: {detail}")


def to_wav16(data, out):
    """Write any audio Sunbird returns as 16-bit PCM mono WAV, converting with ffmpeg if needed."""
    try:
        with wave.open(io.BytesIO(data)) as source:
            if source.getsampwidth() == 2 and source.getnchannels() == 1:
                out.write_bytes(data)
                return source.getframerate()
    except (wave.Error, EOFError):
        pass
    done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-sample_fmt", "s16",
                           str(out)], input=data, capture_output=True)
    if done.returncode:
        sys.exit(f"ffmpeg could not convert Sunbird's audio: {done.stderr.decode(errors='replace')[:300]}")
    with wave.open(str(out)) as converted:
        return converted.getframerate()


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    voices = sub.add_parser("voices")
    voices.add_argument("--language")
    translate = sub.add_parser("translate")
    translate.add_argument("--to", required=True)
    translate.add_argument("--source", default="eng")
    translate.add_argument("--text", required=True)
    speak = sub.add_parser("speak")
    speak.add_argument("--language", required=True)
    speak.add_argument("--text", required=True)
    speak.add_argument("--voice")
    speak.add_argument("--seed", type=int, default=7)
    speak.add_argument("--out", required=True)
    args = parser.parse_args()

    if args.command == "voices":
        print(json.dumps(call("GET", "/tasks/voice/speakers" + (f"?language={args.language}" if args.language else "")), indent=1))
    elif args.command == "translate":
        result = call("POST", "/tasks/translate", {"source_language": args.source, "target_language": args.to, "text": args.text})
        print(json.dumps(result.get("output", result), ensure_ascii=False, indent=1))
    else:
        # "url" mode: the reply is JSON with a signed link. "both" and "stream" sent nothing back
        # within 180 s on 2026-11-16, while "url" answered in 5 s.
        body = {"text": args.text, "language": args.language, "response_mode": "url", "seed": args.seed}
        if args.voice:
            body["voice"] = args.voice
        result = call("POST", "/tasks/audio/speech", body)
        link = result.pop("audio_url")
        result.pop("gcs_object", None)
        with urllib.request.urlopen(link, timeout=120) as response:  # signed storage link: no key sent
            data = response.read()
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        rate = to_wav16(data, out.with_suffix(".wav"))
        meta = {"source": "sunbird", "language": args.language, "seed": args.seed, "text": args.text, **result,
                "bytes": len(data), "wav_rate": rate, "audio": out.with_suffix(".wav").name}
        out.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
