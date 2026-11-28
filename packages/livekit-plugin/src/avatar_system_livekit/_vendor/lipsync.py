"""Viseme timelines from speech timings (prompt M5). Plain Python, no Blender, so the agent, QA and
the Blender clip use the same rules.

Two ways in:
- `from_sapi`: exact phoneme timings (Windows' voice, scripts/voice/sapi_timings.ps1).
- `from_text`: the agreed route for Luganda and Swahili (docs/build-plan.md), where the voice gives
  no timing: the text's sounds are spread over the voiced part of the audio, vowels weighing more
  than consonants and punctuation adding a pause.

Both give segments (start ms, end ms, viseme). `weights` turns them into shape-key weights at a
time: neighbouring visemes cross-fade over RAMP_MS (2 to 3 frames, prompt M5), the weights of
the two visemes in a cross-fade add to 1, so the jaw never closes between two vowels, and every
segment reaches full weight at its middle, so a short sound is never skipped.

`timeline` is the runtime form the player plays: events {"t": ms from utterance start, "v": name}.
"""
from pathlib import Path

import conventions as cv

RAMP_MS = 80.0  # about 2.4 frames at 30 fps
VOWELS = ("aa", "E", "ih", "oh", "ou")

# SAPI 5 US English phone IDs (lang 1033) to ARPAbet. 1-9 are boundaries and stress marks.
SAPI_US = {7: "_", 10: "aa", 11: "ae", 12: "ah", 13: "ao", 14: "aw", 15: "ax", 16: "ay", 17: "b", 18: "ch",
           19: "d", 20: "dh", 21: "eh", 22: "er", 23: "ey", 24: "f", 25: "g", 26: "h", 27: "ih", 28: "iy",
           29: "jh", 30: "k", 31: "l", 32: "m", 33: "n", 34: "ng", 35: "ow", 36: "oy", 37: "p", 38: "r",
           39: "s", 40: "sh", 41: "t", 42: "th", 43: "uh", 44: "uw", 45: "v", 46: "w", 47: "y", 48: "z",
           49: "zh"}

# Text spread: relative length of each kind of unit.
WEIGHT = {"vowel": 1.0, "long_vowel": 1.7, "consonant": 0.55, "comma": 2.2, "stop": 3.0, "space": 0.15}


def load_table(path=None):
    """specs/phonemes.yaml as {"arpabet": {sound: viseme}, "letters": {...}}; checks every viseme name."""
    raw = cv.read_yaml(path or cv.repo_root() / "specs" / "phonemes.yaml")
    table = {"dominance": {k: float(v) for k, v in raw.get("dominance", {}).items()},
             "peak": {k: float(v) for k, v in raw.get("peak", {}).items()}}
    for kind in ("arpabet", "letters"):
        table[kind] = {}
        for viseme, sounds in raw[kind].items():
            if viseme not in cv.VISEMES_15 and viseme != "next":
                raise ValueError(f"phonemes.yaml {kind}: {viseme!r} is not one of the 15 visemes")
            for sound in sounds:
                table[kind][str(sound)] = viseme
    return table


def _resolve_next(units):
    """Give an `h` (viseme "next") the shape of the sound after it, or rest at the end."""
    out = list(units)
    for i in range(len(out) - 1, -1, -1):
        if out[i][2] == "next":
            following = out[i + 1][2] if i + 1 < len(out) else "sil"
            out[i] = (out[i][0], out[i][1], following)
    return out


def merge(segments):
    """Join neighbouring segments with the same viseme."""
    merged = []
    for start, end, viseme in segments:
        if merged and merged[-1][2] == viseme and abs(merged[-1][1] - start) < 1e-6:
            merged[-1] = (merged[-1][0], end, viseme)
        else:
            merged.append((start, end, viseme))
    return merged


def sapi_codes(phoneme):
    """The phone IDs in one SAPI phoneme event (the voice sends them as characters)."""
    return [ord(c) for c in phoneme]


def from_sapi(timings, table):
    """Segments from sapi_timings.ps1 output. Unknown IDs (boundaries, stress) are left out; the
    segment before them runs on."""
    units = []
    for event in timings["phonemes"]:
        codes = event.get("ids") or sapi_codes(event.get("ipa", ""))
        names = [SAPI_US[c] for c in codes if c in SAPI_US]
        if not names:
            continue
        viseme = table["arpabet"].get(names[0])
        if viseme is None:
            raise ValueError(f"no viseme for phoneme {names[0]!r} in specs/phonemes.yaml")
        start = float(event["start"])
        units.append((start, start + float(event["duration"]), viseme))
    units = _resolve_next(units)
    fixed = [(s, units[i + 1][0] if i + 1 < len(units) else e, v) for i, (s, e, v) in enumerate(units)]
    return merge(fixed)


def text_units(text, table):
    """The text as (viseme, kind) units, longest letter match first."""
    sounds = sorted(table["letters"], key=len, reverse=True)
    text = text.lower().replace("’", "'")
    units, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch in ",;:":
            units.append(("sil", "comma"))
            i += 1
            continue
        if ch in ".!?":
            units.append(("sil", "stop"))
            i += 1
            continue
        if ch.isspace() or ch in "-\"()":
            if units and units[-1][1] != "space":
                units.append((None, "space"))
            i += 1
            continue
        match = next((s for s in sounds if text.startswith(s, i)), None)
        if match is None:
            i += 1  # a letter with no shape (an apostrophe on its own): skip it
            continue
        viseme = table["letters"][match]
        kind = "vowel" if match in "aeiou" else "consonant"  # w and y are glides: short
        if kind == "vowel" and text.startswith(match * 2, i):  # Luganda doubles a long vowel
            units.append((viseme, "long_vowel"))
            i += 2
            continue
        units.append((viseme, kind))
        i += len(match)
    return units


def _spread(units, start_ms, end_ms):
    """Time units over [start_ms, end_ms] by their weights."""
    while units and units[-1][1] in ("space", "stop", "comma"):
        units = units[:-1]
    while units and units[0][1] in ("space", "stop", "comma"):
        units = units[1:]
    total = sum(WEIGHT[kind] for _, kind in units)
    if total == 0:
        return []
    scale = (end_ms - start_ms) / total
    timed, at = [], start_ms
    for viseme, kind in units:
        length = WEIGHT[kind] * scale
        if viseme is not None:
            timed.append((at, at + length, viseme))
        elif timed:  # a word gap: the sound before it runs on
            timed[-1] = (timed[-1][0], at + length, timed[-1][2])
        at += length
    return timed


def phrases(units):
    """Split units at commas and full stops."""
    out, current = [], []
    for unit in units:
        if unit[1] in ("comma", "stop"):
            if any(v for v, _ in current):
                out.append(current)
            current = []
        else:
            current.append(unit)
    if any(v for v, _ in current):
        out.append(current)
    return out


def align(parts, chunks):
    """Pair phrases with stretches of speech when their counts differ. Extra pauses: the two
    stretches with the shortest gap join. Missing pauses (a comma read straight through): runs of
    neighbouring phrases join, choosing the split whose lengths best match the stretches."""
    chunks = list(chunks)
    while len(chunks) > len(parts):
        gap = min(range(len(chunks) - 1), key=lambda i: chunks[i + 1][0] - chunks[i][1])
        chunks[gap:gap + 2] = [(chunks[gap][0], chunks[gap + 1][1])]
    if len(chunks) == len(parts):
        return list(zip(parts, chunks))
    from itertools import combinations
    size = [sum(WEIGHT[kind] for _, kind in part) for part in parts]
    length = [high - low for low, high in chunks]
    best = None
    for cuts in combinations(range(1, len(parts)), len(chunks) - 1):
        edges = (0, *cuts, len(parts))
        groups = [sum(size[a:b]) for a, b in zip(edges, edges[1:])]
        score = sum(abs(g / sum(groups) - l / sum(length)) for g, l in zip(groups, length))
        if best is None or score < best[0]:
            best = (score, edges)
    edges = best[1]
    return [([u for part in parts[a:b] for u in part], chunk) for a, b, chunk in zip(edges, edges[1:], chunks)]


def from_text(text, table, start_ms, end_ms, chunks=None):
    """Spread the text's sounds over the voiced part of the audio, [start_ms, end_ms]. With
    `chunks` (voiced_chunks: the stretches of speech between pauses), each phrase or run of phrases
    is spread over its own stretch (align): an even spread over a whole sentence drifts by hundreds
    of ms across a pause (measured on English with exact timings, 2026-11-16)."""
    units = text_units(text, table)
    parts = phrases(units)
    timed = []
    if chunks and len(chunks) > 1 and len(parts) > 1:
        for part, (low, high) in align(parts, chunks):
            pieces = _spread(part, low, high)
            if timed and pieces:
                timed.append((timed[-1][1], pieces[0][0], "sil"))
            timed += pieces
    else:
        timed = _spread(units, start_ms, end_ms)
    timed = _resolve_next(timed)
    return merge([(start_ms, timed[0][0], "sil")] + timed if timed and timed[0][0] > start_ms else timed)


def voiced_chunks(samples, rate, frame_ms=10.0, floor=0.04, gap_ms=150.0):
    """Stretches of speech separated by quiet of at least `gap_ms`, as [(start ms, end ms)]."""
    size = max(1, int(rate * frame_ms / 1000))
    levels = [(sum(x * x for x in samples[i:i + size]) / max(1, len(samples[i:i + size]))) ** 0.5
              for i in range(0, len(samples), size)]
    peak = max(levels) if levels else 0.0
    chunks, start, quiet = [], None, 0
    for i, level in enumerate(levels):
        if peak and level >= floor * peak:
            if start is None:
                start = i
            quiet = 0
        elif start is not None:
            quiet += 1
            if quiet * frame_ms >= gap_ms:
                chunks.append((start * frame_ms, (i - quiet + 1) * frame_ms))
                start, quiet = None, 0
    if start is not None:
        chunks.append((start * frame_ms, (len(levels) - quiet) * frame_ms))
    return chunks


def weights(segments, t, ramp=RAMP_MS):
    """Shape-key weights at time t (ms). A cross-fade at each boundary, never longer than half of
    either neighbour, so each segment is at full weight at its middle."""
    found = {}
    for i, w in segment_weights(segments, t, ramp):
        viseme = segments[i][2]
        found[viseme] = max(found.get(viseme, 0.0), w)
    found.pop("sil", None)  # the rest shape moves nothing
    return found


def segment_weights(segments, t, ramp=RAMP_MS):
    """[(segment index, weight)] at time t, for the segments active then (at most two)."""
    found = []
    for i, (start, end, viseme) in enumerate(segments):
        if not start - ramp <= t <= end + ramp:
            continue
        half = (end - start) / 2
        rise = min(ramp / 2, half, (segments[i - 1][1] - segments[i - 1][0]) / 2) if i > 0 else 0.0
        fall = min(ramp / 2, half, (segments[i + 1][1] - segments[i + 1][0]) / 2) if i + 1 < len(segments) else 0.0
        if t < start - rise or t > end + fall:
            continue
        w = 1.0
        if rise and t < start + rise:
            w = (t - (start - rise)) / (2 * rise)
        elif fall and t > end - fall:
            w = ((end + fall) - t) / (2 * fall)
        w = max(0.0, min(1.0, w))
        w = w * w * (3 - 2 * w)  # smoothstep: the two weights of a cross-fade still add to 1
        if w > 0:
            found.append((i, w))
    return found


def _nearest_vowel(segments, i, step, reach=2):
    """The vowel up to `reach` sounds away in one direction, not across a pause (a cluster such as
    k-l in "clinic" still carries the vowel)."""
    for j in range(i + step, i + step * (reach + 1), step):
        if not 0 <= j < len(segments) or segments[j][2] == "sil":
            return None
        if segments[j][2] in VOWELS:
            return segments[j][2]
    return None


OPEN = ("aa", "E", "ih", "oh")  # shapes whose size is mostly the jaw, so they follow loudness
LOUD_FLOOR = 0.4                # a quiet vowel still opens this share of its shape


def articulate(segments, t, table, loudness=None, ramp=RAMP_MS):
    """Natural weights at time t (ms): `weights` reshaped by coarticulation and loudness.

    A sound with dominance d keeps d of its weight; the rest goes to the vowels next to it, fading
    from the one before to the one after across the sound, so the lips hold the vowel through a
    tongue consonant and the weights still add to 1. Open vowels then scale with the audio's
    loudness (`loudness(t)` 0..1), and each viseme by its `peak`."""
    dominance, peak = table["dominance"], table["peak"]
    out = {}
    for i, w in segment_weights(segments, t, ramp):  # per sound: two sounds can share a viseme
        start, end, viseme = segments[i]
        d = dominance.get(viseme, 1.0)
        out[viseme] = out.get(viseme, 0.0) + w * d
        if d >= 1.0:
            continue
        before = _nearest_vowel(segments, i, -1)
        after = _nearest_vowel(segments, i, 1)
        rest = w * (1 - d)
        f = min(1.0, max(0.0, (t - start) / max(end - start, 1e-6)))
        if before and after:
            out[before] = out.get(before, 0.0) + rest * (1 - f)
            out[after] = out.get(after, 0.0) + rest * f
        elif before or after:
            out[before or after] = out.get(before or after, 0.0) + rest
    level = loudness(t) if loudness else 1.0
    for viseme in list(out):
        gain = peak.get(viseme, 1.0)
        if viseme in OPEN:
            gain *= LOUD_FLOOR + (1 - LOUD_FLOOR) * level
        out[viseme] = min(1.0, out[viseme] * gain)
    out.pop("sil", None)
    return out


def loudness_curve(samples, rate, frame_ms=10.0, smooth_ms=80.0):  # 40 ms followed flutter inside a syllable
    """The audio's loudness as a function of ms, 0..1: RMS per 10 ms, smoothed, divided by the 95th
    percentile so a few loud peaks do not shrink the rest."""
    size = max(1, int(rate * frame_ms / 1000))
    levels = [(sum(x * x for x in samples[i:i + size]) / max(1, len(samples[i:i + size]))) ** 0.5
              for i in range(0, len(samples), size)]
    reach = max(1, int(smooth_ms / frame_ms / 2))
    smoothed = [sum(levels[max(0, i - reach):i + reach + 1]) / len(levels[max(0, i - reach):i + reach + 1])
                for i in range(len(levels))]
    ordered = sorted(smoothed)
    top = ordered[int(0.95 * (len(ordered) - 1))] if ordered else 0.0

    def at(t):
        if not smoothed or top <= 0:
            return 1.0
        i = min(len(smoothed) - 1, max(0, int(t / frame_ms)))
        return min(1.0, smoothed[i] / top)
    return at


def smooth_tracks(tracks, frame_ms, tau_ms=30.0, keep=("PP", "FF")):
    """Zero-phase one-pole smoothing of per-frame weights {viseme: [w...]}: forward then backward,
    so nothing shifts in time. Lip closures are restored to their unsmoothed peak, since a p that
    does not close looks wrong."""
    a = 1.0 - pow(2.718281828, -frame_ms / tau_ms)
    out = {}
    for name, values in tracks.items():
        forward, y = [], values[0] if values else 0.0
        for v in values:
            y += a * (v - y)
            forward.append(y)
        backward, y = [0.0] * len(forward), forward[-1] if forward else 0.0
        for i in range(len(forward) - 1, -1, -1):
            y += a * (forward[i] - y)
            backward[i] = y
        if name in keep:
            backward = [max(s, v) if v > 0.5 else s for s, v in zip(backward, values)]
        out[name] = backward
    return out


def frame_tracks(segments, table, times, loudness=None, natural=True):
    """Per-frame weights {viseme: [w per time]} for the 14 visemes that move (not `sil`), at
    `times` (ms, evenly spaced). The one rule set for the Blender clip and the live agent.

    `natural`: articulate (coarticulation, loudness, peaks), then zero-phase smoothing, then the
    frame nearest each p, b and m's middle closes fully, even when the sound falls between two
    frames (a Luganda "mb" peaked at 0.79 on its frames). Otherwise every sound at full shape."""
    names = [v for v in cv.VISEMES_15 if v != "sil"]
    if natural:
        raw = [articulate(segments, t, table, loudness) for t in times]
    else:
        raw = [weights(segments, t) for t in times]
    tracks = {name: [w.get(name, 0.0) for w in raw] for name in names}
    if not natural or len(times) < 2:
        return tracks
    step = times[1] - times[0]
    tracks = smooth_tracks(tracks, step)
    for start, end, viseme in segments:
        if viseme == "PP":
            k = round(((start + end) / 2 - times[0]) / step)
            if 0 <= k < len(times):
                tracks["PP"][k] = max(tracks["PP"][k], table["peak"].get("PP", 1.0))
    return tracks


def timeline(segments):
    """Runtime events: {"t": ms from utterance start, "v": viseme}, one per segment start."""
    return [{"t": round(start), "v": viseme} for start, _, viseme in segments]


def voiced_span(samples, rate, frame_ms=10.0, floor=0.04):
    """Start and end (ms) of speech in mono samples scaled to -1..1: first and last 10 ms frame
    whose loudness passes `floor` of the loudest frame."""
    size = max(1, int(rate * frame_ms / 1000))
    levels = []
    for i in range(0, len(samples), size):
        frame = samples[i:i + size]
        levels.append((sum(x * x for x in frame) / len(frame)) ** 0.5 if frame else 0.0)
    peak = max(levels) if levels else 0.0
    loud = [i for i, level in enumerate(levels) if peak and level >= floor * peak]
    if not loud:
        return 0.0, 0.0
    return loud[0] * frame_ms, (loud[-1] + 1) * frame_ms


def read_wav(path):
    """16-bit PCM WAV as (mono samples -1..1, rate)."""
    import wave
    import struct
    with wave.open(str(path), "rb") as f:
        rate, channels, width, count = f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes()
        if width != 2:
            raise ValueError(f"{Path(path).name}: {8 * width}-bit audio; give 16-bit PCM")
        data = struct.unpack(f"<{count * channels}h", f.readframes(count))
    return [sum(data[i:i + channels]) / channels / 32768.0 for i in range(0, len(data), channels)], rate
