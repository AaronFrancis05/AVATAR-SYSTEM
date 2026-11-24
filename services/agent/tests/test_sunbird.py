import pytest

from avatar_agent import sunbird, worker


@pytest.mark.parametrize("code, expected", [("lg", "lug"), ("sw", "swa"), ("en", "eng"), ("LUG", "lug")])
def test_persona_codes_map_to_sunbird_codes(code, expected):
    assert sunbird.sunbird_language(code) == expected


def test_sunbird_models_build_sunbird_tts_and_others_go_to_livekit_inference():
    tts = worker.build_tts("sunbird/lg/Namuli")
    assert isinstance(tts, sunbird.TTS)
    assert tts.model == "sunbird-orpheus/lug/Namuli"
    assert not tts.capabilities.streaming
    assert not isinstance(worker.build_tts("cartesia/sonic-3"), sunbird.TTS)


def test_greeting_audio_is_kept_and_reused_but_nothing_else(tmp_path, monkeypatch):
    import asyncio
    import io
    import wave

    monkeypatch.setenv("SUNBIRD_CACHE_DIR", str(tmp_path))
    tts = sunbird.TTS(language="lg", voice="Kato")
    tts.remember("Oli otya? Nkuyambe ntya leero?")
    # A sentence of the greeting is found; a caller's reply text is never kept.
    path = tts._cached("Nkuyambe ntya leero?")
    assert path is not None and path.parent == tmp_path
    assert tts._cached("Ssaawa mmeka?") is None

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sunbird.SAMPLE_RATE)
        w.writeframes(b"\x00\x01" * 2400)  # 0.1 s
    path.write_bytes(buffer.getvalue())
    monkeypatch.delenv("SUNBIRD_KEY", raising=False)  # a network call would fail without the key

    async def voice() -> float:
        frames = [event.frame async for event in tts.synthesize("Nkuyambe ntya leero?")]
        return sum(f.samples_per_channel for f in frames) / sunbird.SAMPLE_RATE

    assert abs(asyncio.run(voice()) - 0.1) < 0.01


def test_luganda_and_swahili_replies_are_kept_short():
    from avatar_agent import persona

    assert "one short sentence" in persona.persona_config({"language": "lg"}).instructions
    assert "one short sentence" not in persona.persona_config({"language": "en"}).instructions
