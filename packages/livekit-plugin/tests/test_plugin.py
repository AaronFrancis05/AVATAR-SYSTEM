"""LiveKit plugin (FR-DEV-02): platform calls, AI disclosure, and the same mouth shapes as the hosted agent."""
import asyncio
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from aiohttp import web

import avatar_system_livekit as plugin
from avatar_system_livekit import visemes
from avatar_system_livekit.platform import AvatarPlatform, PlatformError, with_disclosure

ROOT = Path(__file__).resolve().parents[3]
KEY = "av_test_" + "k" * 32


def test_vendored_rules_match_their_source():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import sync_vendor
    for name, source in sync_vendor.SOURCES.items():
        assert (sync_vendor.VENDOR / name).read_bytes() == source.read_bytes(), f"{name}: run scripts/sync_vendor.py"


def test_greetings_open_with_an_ai_disclosure_unless_they_make_one():
    assert with_disclosure("Hello!") == "You're speaking with an AI assistant. Hello!"
    assert with_disclosure("Gyebale ko.", "lg").startswith("Oyogera n'omuyambi wa AI.")
    assert with_disclosure("I'm an AI tutor. Hi.") == "I'm an AI tutor. Hi."
    assert with_disclosure("", "sw") == "Unazungumza na msaidizi wa AI."


def test_mouth_shapes_are_the_hosted_agents():
    # The hosted module imports `lipsync` (and its `conventions`) by name; load the repo's copies.
    vendored = {name: sys.modules.pop(name) for name in ("lipsync", "conventions")}
    try:
        spec = importlib.util.spec_from_file_location("hosted_visemes", ROOT / "services/agent/src/avatar_agent/visemes.py")
        hosted = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hosted)
    finally:
        sys.modules.update(vendored)
    rate = 16000
    samples = [0.3 * math.sin(2 * math.pi * 180 * k / rate) * (0.5 + 0.5 * math.sin(k / 900)) for k in range(rate * 2)]
    text = "Hello, welcome to the clinic."
    ours = visemes.sentence_chunks("u1", 0, 0.5, text, samples, rate, visemes.load_table())
    theirs = hosted.sentence_chunks("u1", 0, 0.5, text, samples, rate, hosted.load_table())
    assert ours == theirs and len(ours) == 1
    for chunk in ours + [visemes.end_chunk("u1", 1, 2.5)]:
        hosted.check_chunk(chunk)  # the protocol's own rules


class FakeApi:
    def __init__(self):
        self.calls, self.status = [], 201

    def app(self):
        app = web.Application()
        app.router.add_get("/api/v1/personas/{id}", self.persona)
        app.router.add_post("/api/v1/sessions", self.create)
        app.router.add_post("/api/v1/sessions/{id}/end", self.end)
        return app

    async def persona(self, req):
        self.calls.append(("GET", req.path, req.headers["authorization"]))
        return web.json_response({"id": req.match_info["id"], "name": "Tutor", "language": "lg", "greeting": "Gyebale ko."})

    async def create(self, req):
        body = await req.json()
        self.calls.append(("POST", req.path, body))
        if self.status == 402:
            return web.json_response({"error": {"code": "allowance_used", "message": "60 free live minutes used"}}, status=402)
        return web.json_response({"id": "s-1", "mode": body["mode"], "state": "active", "client_token": None}, status=201)

    async def end(self, req):
        self.calls.append(("POST", req.path, None))
        return web.json_response({"id": req.match_info["id"], "state": "ended"})


def run_with_api(check):
    async def go():
        fake = FakeApi()
        runner = web.AppRunner(fake.app())
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            await check(fake, AvatarPlatform(KEY, f"http://127.0.0.1:{port}"))
        finally:
            await runner.cleanup()
    asyncio.run(go())


def test_a_call_is_an_audio_to_video_session_that_ends_through_the_api():
    async def check(fake, api):
        s = await api.start("p-1", room="their-room")
        assert (s.id, s.name, s.language, s.greeting) == ("s-1", "Tutor", "lg", "Gyebale ko.")
        await api.end(s.id)
        assert fake.calls == [
            ("GET", "/api/v1/personas/p-1", f"Bearer {KEY}"),
            ("POST", "/api/v1/sessions", {"persona_id": "p-1", "mode": "audio_to_video", "room": "their-room"}),
            ("POST", "/api/v1/sessions/s-1/end", None),
        ]
        call = plugin.AvatarCall(api, s)
        assert call.greeting() == "Oyogera n'omuyambi wa AI. Gyebale ko."
    run_with_api(check)


def test_used_up_minutes_refuse_the_call():
    async def check(fake, api):
        fake.status = 402
        with pytest.raises(PlatformError) as e:
            await api.start("p-1")
        assert e.value.status == 402 and e.value.code == "allowance_used"
    run_with_api(check)


def test_only_platform_keys_are_accepted():
    with pytest.raises(ValueError):
        AvatarPlatform("sk-something")


def test_the_agent_passes_the_audio_on_and_sends_valid_mouth_shapes(monkeypatch):
    from livekit import rtc
    from livekit.agents import Agent

    rate = 24000

    async def fake_tts(self, text, model_settings):
        sentence = "".join([t async for t in text])
        n = int(rate * (0.4 + 0.02 * len(sentence)))
        tone = (np.sin(2 * np.pi * 200 * np.arange(n) / rate) * 8000).astype(np.int16)
        for i in range(0, n, 2400):
            part = tone[i:i + 2400]
            yield rtc.AudioFrame(part.tobytes(), rate, 1, len(part))

    monkeypatch.setattr(Agent.default, "tts_node", fake_tts)
    agent = plugin.AvatarAgent(instructions="test")
    sent = []

    async def capture(chunk):
        sent.append(chunk)
    agent._send = capture

    async def text():
        for piece in ["Hello there, welcome to the clinic. ", "How can I ", "help you today?"]:
            yield piece

    async def go():
        return [f async for f in agent.tts_node(text(), None)]
    frames = asyncio.run(go())
    assert sum(f.samples_per_channel for f in frames) > rate  # every sample is played, untouched
    assert [c["seq"] for c in sent] == list(range(len(sent))) and sent[-1]["last"] is True
    starts = [c["start"] for c in sent if not c["last"]]
    assert starts == sorted(starts) and starts[0] == 0 and len(starts) == 2  # two sentences (the tokenizer merges very short ones)
    assert any(c["names"] for c in sent)
