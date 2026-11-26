"""Captions for batch videos (FR-VID-03, prompt B5). Plain Python, no Blender.

The voices give no word timings for Luganda and Swahili, so cues are spread over the voiced part
of the audio by length, the same way lipsync.from_text spreads sounds: each cue gets time in
proportion to its characters, and a sentence end adds a short pause. Cues follow common caption
practice: at most two lines of 42 characters, split at sentence ends, then commas, then spaces.
"""
import re

LINE = 42
CUE = 2 * LINE
PAUSE_CHARS = 6  # a sentence end weighs like this many characters of speech


def cues_text(script):
    """The script cut into caption cues of at most CUE characters, in order."""
    text = " ".join(script.split())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    cues = []
    for sentence in sentences:
        while len(sentence) > CUE:
            window = sentence[:CUE + 1]
            cut = max(window.rfind(", "), window.rfind("; "))
            cut = cut + 1 if cut > CUE // 3 else window.rfind(" ")
            if cut <= 0:
                cut = CUE
            cues.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            cues.append(sentence)
    return cues


def lines(cue):
    """A cue as one or two lines, broken at the space nearest the middle."""
    if len(cue) <= LINE:
        return cue
    middle = len(cue) // 2
    spaces = [i for i, c in enumerate(cue) if c == " "]
    if not spaces:
        return cue
    at = min(spaces, key=lambda i: abs(i - middle))
    return f"{cue[:at]}\n{cue[at + 1:]}"


def timed(script, start_ms, end_ms):
    """[(start ms, end ms, text)] spread over the voiced span [start_ms, end_ms]."""
    cues = cues_text(script)
    if not cues:
        return []
    weights = [len(c) + (PAUSE_CHARS if c[-1] in ".!?" else 0) for c in cues]
    span = max(end_ms - start_ms, 1.0)
    out, at = [], float(start_ms)
    for cue, weight in zip(cues, weights):
        length = span * weight / sum(weights)
        out.append((at, at + length, cue))
        at += length
    return out


def _stamp(ms):
    ms = max(0, round(ms))
    return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def webvtt(cues):
    """WebVTT text for timed cues."""
    blocks = ["WEBVTT", ""]
    for i, (start, end, text) in enumerate(cues, 1):
        blocks += [str(i), f"{_stamp(start)} --> {_stamp(end)}", lines(text), ""]
    return "\n".join(blocks)
