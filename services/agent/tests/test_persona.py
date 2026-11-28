"""The agent serves the session's persona and keeps the session's state (FR-PER-01, UC-06)."""
import asyncio
import json
from typing import Any

import pytest
from aiohttp import web

from avatar_agent import persona

SESSION = "11111111-1111-4111-8111-111111111111"
PERSONA = "22222222-2222-4222-8222-222222222222"
ORG = "33333333-3333-4333-8333-333333333333"


def test_reads_session_and_persona_from_dispatch_metadata():
    job = persona.parse_job(json.dumps({"session_id": SESSION, "persona_id": PERSONA}))
    assert job == persona.Job(SESSION, PERSONA)


@pytest.mark.parametrize("metadata", [None, "", "not json", "[1]", '{"session_id": "x"}', '{"session_id": 1, "persona_id": 2}'])
def test_rooms_without_a_full_job_get_none(metadata):
    assert persona.parse_job(metadata) is None


def test_customer_prompt_comes_first_and_platform_rules_always_follow():
    cfg = persona.persona_config({"name": "Tutor", "system_prompt": "  You teach fractions.  ", "greeting": "Hi!",
                                  "language": "en", "voices": {"provider": "livekit-inference",
                                                               "provider_voice": "cartesia/sonic-3"}})
    assert cfg.instructions.startswith("You teach fractions.")
    assert cfg.instructions.endswith(persona.PLATFORM_RULES + persona.today_line())  # then today's date
    assert "You are an AI" in cfg.instructions  # FR-RTS-11
    assert (cfg.greeting, cfg.tts_model, cfg.language) == ("You're speaking with an AI assistant. Hi!", "cartesia/sonic-3", "en")


def test_empty_persona_gets_rules_generic_greeting_and_default_voice():
    cfg = persona.persona_config({"system_prompt": "", "greeting": " ", "voices": {"provider": "sunbird",
                                                                                   "provider_voice": "Rehema"}})
    assert cfg.instructions == persona.PLATFORM_RULES + persona.today_line()
    assert cfg.greeting == persona.GENERIC_GREETING
    assert cfg.tts_model == persona.DEFAULT_TTS  # Sunbird is T1


def test_languages_not_live_yet_run_in_english():
    assert persona.persona_config({"language": "fr"}).language == "en"


@pytest.mark.parametrize("language, name", [("lg", "Luganda"), ("sw", "Swahili")])
def test_luganda_and_swahili_are_live_and_the_model_is_told_to_reply_in_them(language, name):
    config = persona.persona_config({"language": language, "system_prompt": "Help with bookings."})
    assert config.language == language
    assert config.instructions.startswith("Help with bookings.")
    assert f"Always reply in {name}" in config.instructions
    assert "reply in" not in persona.persona_config({"language": "en"}).instructions


def test_sunbird_voices_carry_their_language():
    voice = {"provider": "sunbird", "provider_voice": "Namuli", "language": "lg"}
    assert persona.persona_config({"language": "lg", "voices": voice}).tts_model == "sunbird/lg/Namuli"
    # A Sunbird voice without its language cannot be named (speakers repeat across languages).
    assert persona.voice_model({"provider": "sunbird", "provider_voice": "Namuli"}) is None
    assert persona.voice_model({"provider": "elsewhere", "provider_voice": "x"}) is None


class FakeSupabase:
    """Just enough of PostgREST for personas and sessions."""

    def __init__(self) -> None:
        self.personas: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.auth: list[str] = []
        self.allowance: dict[str, Any] | None = {"live_left_s": 42.5}
        self.usage: list[dict[str, Any]] = []

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/rest/v1/personas", self.get_personas)
        app.router.add_get("/rest/v1/sessions", self.get_sessions)
        app.router.add_patch("/rest/v1/sessions", self.patch_sessions)
        app.router.add_post("/rest/v1/rpc/org_allowance", self.org_allowance)
        app.router.add_post("/rest/v1/usage_events", self.post_usage)
        return app

    async def org_allowance(self, req: web.Request) -> web.Response:
        assert (await req.json()) == {"org": "org-1"}
        return web.json_response(self.allowance)

    async def post_usage(self, req: web.Request) -> web.Response:
        self.usage += await req.json()
        return web.Response(status=201)

    async def get_personas(self, req: web.Request) -> web.Response:
        self.auth.append(req.headers.get("apikey", ""))
        row = self.personas.get(req.query["id"].removeprefix("eq."))
        return web.json_response([row] if row else [])

    async def get_sessions(self, req: web.Request) -> web.Response:
        row = self.sessions.get(req.query["id"].removeprefix("eq."))
        return web.json_response([row] if row else [])

    async def patch_sessions(self, req: web.Request) -> web.Response:
        row = self.sessions.get(req.query["id"].removeprefix("eq."))
        assert req.query["state"] == "not.in.(ended,failed)"
        if not row or row["state"] in ("ended", "failed"):
            return web.json_response([])
        row.update(await req.json())
        return web.json_response([row])


def run_with_fake(fn):
    async def main():
        fake = FakeSupabase()
        runner = web.AppRunner(fake.app())
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            await fn(fake, persona.SessionStore(f"http://127.0.0.1:{port}", "sb_secret_test"))
        finally:
            await runner.cleanup()

    asyncio.run(main())


def seed(fake: FakeSupabase, status: str = "active", session_org: str = ORG) -> None:
    fake.personas[PERSONA] = {"name": "Tutor", "language": "en", "system_prompt": "Teach.", "greeting": "Hello pupil.",
                              "status": status, "org_id": ORG,
                              "voices": {"provider": "livekit-inference", "provider_voice": "cartesia/sonic-3"}}
    fake.sessions[SESSION] = {"id": SESSION, "org_id": session_org, "persona_id": PERSONA, "state": "waiting_for_client"}


def test_loads_the_persona_with_the_service_key():
    async def check(fake, store):
        seed(fake)
        cfg = await store.persona(persona.Job(SESSION, PERSONA))
        assert cfg.greeting == "You're speaking with an AI assistant. Hello pupil."
        assert fake.auth == ["sb_secret_test"]
    run_with_fake(check)


@pytest.mark.parametrize("status,session_org", [("disabled", ORG), ("active", "44444444-4444-4444-8444-444444444444")])
def test_refuses_a_disabled_persona_or_a_session_of_another_organisation(status, session_org):
    async def check(fake, store):
        seed(fake, status, session_org)
        with pytest.raises(persona.PersonaUnavailable):
            await store.persona(persona.Job(SESSION, PERSONA))
    run_with_fake(check)


def test_unknown_persona_and_unreachable_database_are_refused():
    async def check(fake, store):
        with pytest.raises(persona.PersonaUnavailable):
            await store.persona(persona.Job(SESSION, PERSONA))
        dead = persona.SessionStore("http://127.0.0.1:9", "k")
        with pytest.raises(persona.PersonaUnavailable):
            await dead.persona(persona.Job(SESSION, PERSONA))
    run_with_fake(check)


def test_moves_the_session_to_active_then_ended_with_active_seconds():
    async def check(fake, store):
        seed(fake)
        job = persona.Job(SESSION, PERSONA)
        await store.started(job)
        assert fake.sessions[SESSION]["state"] == "active"
        assert fake.sessions[SESSION]["started_at"]
        await asyncio.sleep(0.1)
        await store.ended(job, "user_left")
        row = fake.sessions[SESSION]
        assert (row["state"], row["end_reason"]) == ("ended", "user_left")
        assert 0.07 <= row["active_seconds"] < 5  # Windows' clock ticks about every 15 ms
    run_with_fake(check)


def test_never_reopens_a_session_the_api_already_ended():
    async def check(fake, store):
        seed(fake)
        fake.sessions[SESSION].update(state="ended", end_reason="api")
        await store.ended(persona.Job(SESSION, PERSONA), "user_left")
        assert fake.sessions[SESSION]["end_reason"] == "api"
    run_with_fake(check)


def test_the_model_is_told_today_in_east_africa_time():
    from datetime import UTC, datetime

    # 22:30 UTC on a Monday is already Tuesday in Kampala.
    config = persona.persona_config({"language": "en"}, now=datetime(2026, 11, 23, 22, 30, tzinfo=UTC))
    assert "Today is Tuesday 24 November 2026, East Africa Time." in config.instructions


def test_facts_not_in_the_prompt_are_never_stated():
    rules = persona.persona_config({"system_prompt": "You greet visitors at a clinic."}).instructions
    assert "Never state a time, day, date, price, phone number, address or name" in rules


def test_every_greeting_discloses_an_ai_at_the_start():
    # FR-RTS-11, NFR-CMP-02: a greeting that does not say it is an AI gets the disclosure first.
    assert persona.with_disclosure("Hello, this is the prize desk.", "en") == \
        "You're speaking with an AI assistant. Hello, this is the prize desk."
    assert persona.with_disclosure("Karibu kliniki yetu.", "sw").startswith(persona.DISCLOSURES["sw"])
    assert persona.with_disclosure("Oli otya?", "lg").startswith(persona.DISCLOSURES["lg"])
    # One that already says so is left alone, in any spelling.
    for said in ("Hi, I'm Amara, an AI assistant.", "I am an A.I. tutor.", "Hello from an artificial intelligence."):
        assert persona.with_disclosure(said, "en") == said
    # "said" or "aid" are not a disclosure.
    assert persona.with_disclosure("We said we would aid you.", "en").startswith(persona.DISCLOSURES["en"])


def test_persona_greetings_carry_the_disclosure():
    assert persona.persona_config({"greeting": "Welcome to Kampala Fresh Bakery."}).greeting.startswith("You're speaking")
    assert persona.persona_config({}).greeting == persona.GENERIC_GREETING


def test_live_allowance_and_token_usage_go_through_the_store():
    # FR-BIL-01, FR-BIL-02: the agent reads what is left and records tokens; no limit reads as None.
    async def check(fake, store):
        assert await store.live_seconds_left("org-1") == 42.5
        fake.allowance = {"live_left_s": None}
        assert await store.live_seconds_left("org-1") is None
        job = persona.Job(session_id="s-1", persona_id="p-1")
        await store.record_tokens(job, "org-1", 120, 30)
        await store.record_tokens(job, "org-1", 0, 0)  # nothing to record: no call
        assert fake.usage == [
            {"org_id": "org-1", "session_id": "s-1", "kind": "llm_tokens_in", "quantity": 120},
            {"org_id": "org-1", "session_id": "s-1", "kind": "llm_tokens_out", "quantity": 30},
        ]

    run_with_fake(check)
    # An unreachable database never stops a call: no cap rather than an error.
    assert asyncio.run(persona.SessionStore("http://127.0.0.1:9", "k").live_seconds_left("org-1")) is None


def test_the_call_ends_when_the_last_caller_leaves_not_when_the_room_closes():
    # FR-BIL-01: an empty room stays open about a minute, which must not be metered.
    from avatar_agent import worker

    handlers, ended = {}, []

    class Room:
        remote_participants = {"caller": object(), "observer": object()}

        def on(self, event, fn):
            handlers[event] = fn

    class Ctx:
        room = Room()

        def shutdown(self, reason=""):
            ended.append(reason)

    ctx = Ctx()
    worker.end_when_caller_leaves(ctx)
    ctx.room.remote_participants = {"observer": object()}
    handlers["participant_disconnected"](object())
    assert ended == []  # someone is still in the call
    ctx.room.remote_participants = {}
    handlers["participant_disconnected"](object())
    assert ended == ["user_left"]


def test_the_call_ends_with_a_spoken_reason_when_the_allowance_runs_out():
    from avatar_agent import worker

    said, ended = [], []

    class Session:
        async def interrupt(self):
            said.append("(interrupted)")

        def say(self, text, allow_interruptions=True):
            said.append(text)

            async def done():
                return None
            return done()

    class Ctx:
        def shutdown(self, reason=""):
            ended.append(reason)

    asyncio.run(worker.end_when_used(Ctx(), Session(), 0.01, "sw"))
    assert said == ["(interrupted)", persona.ALLOWANCE_ENDED["sw"]]
    assert ended == ["allowance_used"]
