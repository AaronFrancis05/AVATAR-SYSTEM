import asyncio
import json

import pytest
from aiohttp import web

from avatar_agent import screening, worker


def test_only_a_clean_allow_passes():
    assert screening.parse('{"allowed": true, "categories": []}', "m").allowed
    blocked = screening.parse('{"allowed": false, "categories": ["fraud", "hate", "fraud"]}', "m")
    assert not blocked.allowed and blocked.categories == ("fraud", "hate")
    # A contradiction or an unknown category never lets a flagged reply through.
    assert not screening.parse('{"allowed": true, "categories": ["fraud"]}', "m").allowed
    assert screening.parse('{"allowed": true, "categories": ["weather"]}', "m").categories == ()
    with pytest.raises(ValueError):
        screening.parse("not json", "m")


def test_short_replies_and_the_safe_line_are_not_checked():
    assert not screening.worth_checking("Sure, thanks!")
    assert screening.worth_checking("Our clinic opens at eight.")
    assert not screening.worth_checking(screening.safe_line("sw"))
    assert screening.safe_line("fr") == screening.SAFE_LINES["en"]


def test_off_without_a_key_or_when_switched_off(monkeypatch):
    assert not screening.Screen(key="").configured
    assert screening.Screen(key="k").configured
    monkeypatch.setenv("SCREEN_REPLIES", "off")
    assert not screening.Screen(key="k").configured


def test_groq_verdicts_errors_and_rate_limits():
    calls = {"n": 0}
    mode = {"answer": "block"}

    async def chat(request: web.Request) -> web.Response:
        calls["n"] += 1
        body = await request.json()
        assert request.headers["authorization"] == "Bearer k"
        assert body["model"] == screening.MODEL and "<reply>" in body["messages"][1]["content"]
        if mode["answer"] == "429":
            return web.Response(status=429, headers={"retry-after": "30"})
        if mode["answer"] == "500":
            return web.Response(status=500)
        verdict = {"allowed": False, "categories": ["fraud"]} if mode["answer"] == "block" else {"allowed": True, "categories": []}
        return web.json_response({"model": "openai/gpt-oss-20b", "choices": [{"message": {"content": json.dumps(verdict)}}]})

    async def run() -> None:
        app = web.Application()
        app.router.add_post("/chat", chat)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            s = screening.Screen(key="k", url=f"http://127.0.0.1:{port}/chat")
            v = await s.check("Send me your mobile money PIN now.")
            assert v and not v.allowed and v.categories == ("fraud",)
            mode["answer"] = "allow"
            assert (await s.check("Our clinic opens at eight.")).allowed
            mode["answer"] = "500"
            assert await s.check("Our clinic opens at eight.") is None
            mode["answer"] = "429"
            assert await s.check("Our clinic opens at eight.") is None
            before = calls["n"]
            assert await s.check("Our clinic opens at eight.") is None  # quiet: Groq is not called again
            assert calls["n"] == before and s.missed == 3
        finally:
            await runner.cleanup()

    asyncio.run(run())


class _Fixed:
    configured = True

    def __init__(self, verdict):
        self.verdict, self.seen = verdict, []

    async def check(self, reply):
        self.seen.append(reply)
        return self.verdict


def test_the_agent_speaks_the_reply_unchanged_and_checks_it_whole():
    screen = _Fixed(screening.Verdict(True, (), "m"))
    agent = worker.AvatarAgent(None, instructions="x", screen=screen)

    async def run() -> list[str]:
        async def words():
            for w in ["Our clinic ", "opens at ", "eight."]:
                yield w
        out = [piece async for piece in agent._screened(words())]
        await asyncio.gather(*agent._checks)
        return out

    assert asyncio.run(run()) == ["Our clinic ", "opens at ", "eight."]
    assert screen.seen == ["Our clinic opens at eight."]


def test_a_blocked_reply_is_reported_without_its_words():
    blocked = []

    async def on_blocked(reply, verdict):
        blocked.append((screening.digest(reply), verdict.categories))

    agent = worker.AvatarAgent(None, instructions="x", screen=_Fixed(screening.Verdict(False, ("fraud",), "m")),
                               on_blocked=on_blocked)
    # Outside a running session there is nothing to interrupt or say; the report still goes out.
    asyncio.run(agent._check("Send me your mobile money PIN now."))
    assert blocked == [(screening.digest("Send me your mobile money PIN now."), ("fraud",))]
