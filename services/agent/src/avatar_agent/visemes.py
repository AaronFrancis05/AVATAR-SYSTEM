"""Mouth shapes for the agent's speech, sent to the browser (FR-RTS-06 3D mode, prompt M5).

The message is `VisemeChunk` in packages/protocol/src/index.ts; tests hold both sides to
packages/protocol/fixtures/visemes.json. The weights come from the same rules as the Blender clip
(avatar-assets/scripts/blender/lib/lipsync.py: text spread over the voiced audio, coarticulation,
loudness, smoothing, closed lips on p, b and m).

LiveKit Inference gives no word or phoneme timing, so each sentence's text is spread over that
sentence's audio once the sentence is fully voiced (the method agreed for Luganda and Swahili,
docs/build-plan.md). A sentence's chunks are therefore sent after its audio starts; the player
moves the jaw from the audio level until they arrive.
"""
from __future__ import annotations

import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[4] / "avatar-assets" / "scripts" / "blender" / "lib"
sys.path.insert(0, str(LIB))
import lipsync as ls  # noqa: E402

TOPIC = "visemes"
FPS = 30
CHUNK_FRAMES = 60  # 2 s per message: about 2.5 kB, well inside a reliable data packet


def load_table() -> dict:
    return ls.load_table()


def sentence_chunks(utt: str, seq: int, start_s: float, text: str, samples: list[float], rate: int,
                    table: dict) -> list[dict]:
    """Chunks for one voiced sentence. `samples` is the sentence's mono audio, -1 to 1; `start_s`
    is where it begins in the reply's audio. Frames cover the whole sentence audio, so the next
    sentence starts where this one ends."""
    length_ms = len(samples) * 1000.0 / rate
    count = max(1, round(length_ms / 1000.0 * FPS))
    times = [k * 1000.0 / FPS for k in range(count)]
    low, high = ls.voiced_span(samples, rate)
    segments = ls.from_text(text, table, low, high, ls.voiced_chunks(samples, rate)) if high > low else []
    tracks = ls.frame_tracks(segments, table, times, ls.loudness_curve(samples, rate))
    chunks = []
    for first in range(0, count, CHUNK_FRAMES):
        rows = range(first, min(count, first + CHUNK_FRAMES))
        names = [n for n, values in tracks.items() if any(round(values[k] * 100) for k in rows)]
        chunks.append({
            "v": 1, "type": "visemes", "utt": utt, "seq": seq + len(chunks),
            "start": round(start_s + first / FPS, 4), "fps": FPS, "names": names,
            "w": [[min(100, max(0, round(tracks[n][k] * 100))) for n in names] for k in rows],
            "src": "text", "last": False,
        })
    return chunks


def end_chunk(utt: str, seq: int, start_s: float) -> dict:
    """The reply's closing message: no frames, `last` set."""
    return {"v": 1, "type": "visemes", "utt": utt, "seq": seq, "start": round(start_s, 4), "fps": FPS,
            "names": [], "w": [], "src": "text", "last": True}


def check_chunk(m: dict) -> None:
    """The same rules as parseVisemeChunk in packages/protocol; raises ValueError."""
    names = m.get("names")
    if m.get("v") != 1 or m.get("type") != "visemes":
        raise ValueError("version or type")
    if not isinstance(m.get("utt"), str) or not m["utt"]:
        raise ValueError("utt")
    if not isinstance(m.get("seq"), int) or m["seq"] < 0:
        raise ValueError("seq")
    if not isinstance(m.get("start"), (int, float)) or m["start"] < 0:
        raise ValueError("start")
    if not isinstance(m.get("fps"), (int, float)) or m["fps"] <= 0:
        raise ValueError("fps")
    moving = set(ls.cv.VISEMES_15) - {"sil"}
    if not isinstance(names, list) or any(n not in moving for n in names) or len(set(names)) != len(names):
        raise ValueError("names")
    for row in m.get("w", None) if isinstance(m.get("w"), list) else [None]:
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError("a row's length is not the number of names")
        if any(not isinstance(x, int) or not 0 <= x <= 100 for x in row):
            raise ValueError("a weight outside 0 to 100")
    if m.get("src") not in ("text", "phonemes") or not isinstance(m.get("last"), bool):
        raise ValueError("src or last")
