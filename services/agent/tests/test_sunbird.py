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


def test_own_gpu_is_off_unless_url_and_token_are_both_set(monkeypatch):
    monkeypatch.delenv("VOICE_URL", raising=False)
    monkeypatch.setenv("VOICE_TOKEN", "t")
    assert sunbird.own_gpu() is None
    monkeypatch.setenv("VOICE_URL", "https://x--avatar-voice-voice-web.modal.run/")
    assert sunbird.own_gpu() == ("https://x--avatar-voice-voice-web.modal.run", "t")
    assert sunbird._own_url("https://x--avatar-voice-voice-web.modal.run", "hear") ==         "https://x--avatar-voice-voice-web.modal.run/hear"


def test_own_speakers_default_per_language_and_can_be_overridden(monkeypatch):
    monkeypatch.delenv("VOICE_SPEAKERS", raising=False)
    assert sunbird.own_speaker("lug") == "salt_lug_0001"
    monkeypatch.setenv("VOICE_SPEAKERS", "swa=waxal_swa_0002")
    assert sunbird.own_speaker("swa") == "waxal_swa_0002"
    assert sunbird.own_speaker("lug") == "salt_lug_0001"


def _stand_in(monkeypatch, *, ready: bool, speak_status: int = 200):
    """A local stand-in for infra/modal/voice_app.py and for Sunbird's API, on one port."""
    from aiohttp import web

    seen: dict = {"sunbird_speech": 0, "own_speech": 0}

    async def ready_view(request):
        seen["ready_auth"] = request.headers.get("authorization")
        if not ready:
            await asyncio.sleep(5)  # a booting container: the agent's 1.5 s check gives up
        return web.json_response({"ready": True})

    async def speak(request):
        seen["own_speech"] += 1
        seen["speaker"] = (await request.json())["speaker"]
        if speak_status != 200:
            return web.Response(status=speak_status)
        resp = web.StreamResponse(headers={"content-type": "audio/pcm"})
        await resp.prepare(request)
        pcm = b"\x01\x00" * 2400  # 0.1 s
        for i in range(0, len(pcm), 333):  # odd chunk sizes split samples
            await resp.write(pcm[i:i + 333])
        await resp.write_eof()
        return resp

    async def hear(request):
        seen["language"] = request.query["language"]
        return web.json_response({"text": "oli otya", "seconds": 0.2})

    async def sunbird_speech(request):
        seen["sunbird_speech"] += 1
        return web.json_response({"audio_url": f"{request.scheme}://{request.host}/file.wav"})

    async def sunbird_file(request):
        return web.Response(body=sunbird._pcm_to_wav(b"\x02\x00" * 4800), content_type="audio/wav")  # 0.2 s

    import asyncio

    app = web.Application()
    app.router.add_get("/ready", ready_view)
    app.router.add_post("/speak", speak)
    app.router.add_post("/hear", hear)
    app.router.add_post("/tasks/audio/speech", sunbird_speech)
    app.router.add_get("/file.wav", sunbird_file)
    return app, seen


async def _serve(app, monkeypatch):
    from aiohttp import web

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    monkeypatch.setenv("VOICE_URL", url)
    monkeypatch.setenv("VOICE_TOKEN", "secret")
    monkeypatch.setenv("SUNBIRD_KEY", "k")
    monkeypatch.setattr(sunbird, "BASE", url)
    monkeypatch.setattr(sunbird, "gpu", sunbird._Gpu())
    return runner


async def _voice(text: str = "Oli otya?") -> float:
    tts = sunbird.TTS(language="lg", voice="Kato")
    frames = [e.frame async for e in tts.synthesize(text)]
    await tts.aclose()
    return sum(f.samples_per_channel for f in frames) / sunbird.SAMPLE_RATE


def test_a_ready_gpu_streams_speech_and_hears_with_the_token(monkeypatch):
    import asyncio

    from livekit import rtc

    app, seen = _stand_in(monkeypatch, ready=True)

    async def run():
        runner = await _serve(app, monkeypatch)
        try:
            seconds = await _voice()
            stt = sunbird.STT(language="lg")
            event = await stt.recognize([rtc.AudioFrame(b"\x00\x00" * 1600, 16000, 1, 1600)])
            await stt.aclose()
            return seconds, event.alternatives[0].text
        finally:
            await runner.cleanup()

    seconds, text = asyncio.run(run())
    assert abs(seconds - 0.1) < 0.01  # our GPU's 0.1 s, not Sunbird's 0.2 s
    assert text == "oli otya"
    assert seen["ready_auth"] == "Bearer secret" and seen["speaker"] == "salt_lug_0001"
    assert seen["language"] == "lg" and seen["sunbird_speech"] == 0


def test_a_cold_gpu_is_woken_and_sunbird_answers_meanwhile(monkeypatch):
    import asyncio

    app, seen = _stand_in(monkeypatch, ready=False)

    async def run():
        runner = await _serve(app, monkeypatch)
        try:
            seconds = await _voice()
            waking = sunbird.gpu.waking is not None
            if sunbird.gpu.waking:
                sunbird.gpu.waking.cancel()
            return seconds, waking
        finally:
            await runner.cleanup()

    seconds, waking = asyncio.run(run())
    assert abs(seconds - 0.2) < 0.01  # Sunbird's audio
    assert waking and seen["own_speech"] == 0 and seen["sunbird_speech"] == 1


def test_a_failing_gpu_falls_back_to_sunbird_for_that_sentence(monkeypatch):
    import asyncio

    app, seen = _stand_in(monkeypatch, ready=True, speak_status=500)

    async def run():
        runner = await _serve(app, monkeypatch)
        try:
            return await _voice(), sunbird.gpu.ready_until
        finally:
            await runner.cleanup()

    seconds, ready_until = asyncio.run(run())
    assert abs(seconds - 0.2) < 0.01
    assert seen["own_speech"] == 1 and seen["sunbird_speech"] == 1
    assert ready_until == 0.0  # marked down until /ready answers again
