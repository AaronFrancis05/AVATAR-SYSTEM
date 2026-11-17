import json
import math
from pathlib import Path

import pytest

from avatar_agent import visemes

FIXTURES = json.loads(
    (Path(__file__).resolve().parents[3] / "packages" / "protocol" / "fixtures" / "visemes.json").read_text()
)
TABLE = visemes.load_table()
RATE = 24000


def speech(*parts: tuple[float, bool]) -> list[float]:
    """Mono audio from (seconds, voiced) parts: a 180 Hz tone with a 4 Hz syllable swell, or silence."""
    out: list[float] = []
    for seconds, voiced in parts:
        n = int(seconds * RATE)
        if voiced:
            out += [0.5 * abs(math.sin(math.pi * 4 * i / RATE)) * math.sin(2 * math.pi * 180 * i / RATE) for i in range(n)]
        else:
            out += [0.0] * n
    return out


@pytest.mark.parametrize("message", FIXTURES["valid"])
def test_accepts_the_shared_valid_fixtures(message):
    visemes.check_chunk(message)


@pytest.mark.parametrize("case", FIXTURES["invalid"], ids=lambda c: c["why"])
def test_rejects_the_shared_invalid_fixtures(case):
    with pytest.raises(ValueError):
        visemes.check_chunk(case["message"])


def test_a_sentence_covers_its_audio_and_passes_the_protocol():
    audio = speech((0.1, False), (1.2, True), (0.3, False), (1.4, True), (0.2, False))
    chunks = visemes.sentence_chunks("r1", 0, 0.0, "Hello there, my friend.", audio, RATE, TABLE)
    for chunk in chunks:
        visemes.check_chunk(json.loads(json.dumps(chunk)))
    frames = sum(len(c["w"]) for c in chunks)
    assert frames == round(len(audio) / RATE * visemes.FPS)
    assert [c["seq"] for c in chunks] == [0, 1]  # 3.2 s in 2 s messages
    assert chunks[1]["start"] == pytest.approx(2.0)


def test_a_later_sentence_starts_where_the_reply_has_got_to():
    audio = speech((1.0, True))
    chunks = visemes.sentence_chunks("r1", 4, 2.5, "Yes.", audio, RATE, TABLE)
    assert chunks[0]["seq"] == 4
    assert chunks[0]["start"] == pytest.approx(2.5)


def test_lips_close_fully_on_a_b():
    audio = speech((1.5, True))
    chunks = visemes.sentence_chunks("r1", 0, 0.0, "Bob, maybe.", audio, RATE, TABLE)
    column = chunks[0]["names"].index("PP")
    assert max(row[column] for row in chunks[0]["w"]) == round(TABLE["peak"].get("PP", 1.0) * 100)


def test_silence_moves_nothing():
    chunks = visemes.sentence_chunks("r1", 0, 0.0, "Hello.", speech((0.8, False)), RATE, TABLE)
    assert chunks[0]["names"] == []
    assert len(chunks[0]["w"]) == 24


def test_end_chunk_is_valid_and_last():
    end = visemes.end_chunk("r1", 3, 4.2)
    visemes.check_chunk(end)
    assert end["last"] and end["w"] == []
