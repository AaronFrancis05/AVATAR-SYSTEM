"""Mouth shapes for speech, as VisemeChunk messages (packages/protocol), the same rules as the
hosted agent (services/agent visemes.py) and the Blender clips: each sentence's text is spread over
that sentence's voiced audio, with coarticulation, loudness and closed lips on p, b and m."""
from __future__ import annotations

import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parent / "_vendor"
sys.path.insert(0, str(VENDOR))
import lipsync as ls  # noqa: E402

TOPIC = "visemes"
FPS = 30
CHUNK_FRAMES = 60  # 2 s per message: about 2.5 kB, well inside a reliable data packet


def load_table() -> dict:
    return ls.load_table(VENDOR / "phonemes.yaml")


def sentence_chunks(utt: str, seq: int, start_s: float, text: str, samples: list[float], rate: int,
                    table: dict) -> list[dict]:
    """Chunks for one voiced sentence; `samples` is its mono audio (-1 to 1) and `start_s` where it
    begins in the reply's audio."""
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
