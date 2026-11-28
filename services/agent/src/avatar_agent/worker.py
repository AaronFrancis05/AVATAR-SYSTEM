"""Live voice conversation over LiveKit, with latency reported per stage (FR-RTS-02, NFR-OBS-01).

    uv run python -m avatar_agent.worker start

Speech runs on LiveKit Inference until the GPU is available. `ASR_PROVIDER` and `TTS_PROVIDER`
take an Inference model name, so each stage stays behind one switch (NFR-MNT-01).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterable, Awaitable, Callable
from pathlib import Path
from typing import Any

import numpy as np
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    ModelSettings,
    cli,
    inference,
    room_io,
    tokenize,
)
from livekit.agents import tts as tts_base
from livekit.plugins import silero

from avatar_agent import persona, screening, sunbird, visemes
from avatar_agent.llm_provider import build_llm

load_dotenv(Path(__file__).resolve().parents[4] / ".env.local")

AGENT_NAME = os.environ.get("AGENT_NAME") or "avatar"  # a local test worker can take its own name
LATENCY_TOPIC = "latency"
GREETING = "Hi, I'm Amara, an AI assistant. What can I help you with?"
INSTRUCTIONS = (
    "You are Amara, a friendly AI assistant speaking aloud in a live conversation. "
    "Reply in one or two short sentences of plain speech, with no lists or markdown. "
    "If you do not know something, say so instead of guessing. "
    "If anyone asks, say that you are an AI."
)
STAGES = ("transcription_delay", "end_of_turn_delay", "llm_node_ttft", "tts_node_ttfb")

logger = logging.getLogger("avatar-agent")


def latency_report(metrics: dict[str, Any]) -> dict[str, float] | None:
    """Reduce a turn's metrics to stage timings in ms, or None if it has none of them."""
    report = {
        stage: round(metrics[stage] * 1000) for stage in STAGES if metrics.get(stage) is not None
    }
    return report or None


def vad_silence() -> float:
    """Seconds of silence before the VAD reports the end of speech. The turn cannot end before
    that, so silero's default 0.55 s set the 577 ms end-of-turn delay at Gate P1 (2026-11-17;
    1,520 ms median reply). LiveKit's turn-detector model (picked automatically, 0.3 s minimum
    wait) still judges whether the sentence is finished, so a shorter silence should not cut
    people off mid-sentence. Tune with VAD_SILENCE_S."""
    return float(os.environ.get("VAD_SILENCE_S", "0.35"))


# Languages heard by Sunbird rather than LiveKit Inference (Deepgram lists neither).
SUNBIRD_HEARS = {"lg", "sw"}


def vad_patience() -> float:
    """Seconds to wait after the VAD's end of speech before replying, for languages without
    LiveKit's turn-detector model (Luganda, Swahili: FT-10's fallback). Longer than English's
    0.35 s silence so a pause mid-sentence does not end the turn. Tune with VAD_PATIENCE_S."""
    return float(os.environ.get("VAD_PATIENCE_S", "0.6"))


def build_tts(model: str) -> tts_base.TTS:
    """A LiveKit Inference model name, or `sunbird/<lang>/<speaker>` (persona.voice_model)."""
    if model.startswith("sunbird/"):
        _, language, voice = model.split("/", 2)
        return sunbird.TTS(language=language, voice=voice)
    return inference.TTS(model)


def build_session(vad: silero.VAD, tts_model: str | None = None, language: str = "en") -> AgentSession:
    # Preemptive LLM generation is on by default. Preemptive TTS stays off: a discarded
    # preemptive reply would still send viseme chunks for audio that never plays.
    # TTS_PROVIDER, when set, overrides the persona's voice for every session (tests, fallbacks).
    tts = build_tts(os.environ.get("TTS_PROVIDER") or tts_model or persona.DEFAULT_TTS)
    if language in SUNBIRD_HEARS:
        # Sunbird does not stream, so the session cuts speech with the VAD and sends each
        # utterance whole; LiveKit's turn detector does not cover these languages.
        return AgentSession(stt=sunbird.STT(language=language), llm=build_llm(), tts=tts, vad=vad,
                            turn_detection="vad", min_endpointing_delay=vad_patience())
    return AgentSession(
        stt=inference.STT(os.environ.get("ASR_PROVIDER", "deepgram/nova-3"), language=language),
        llm=build_llm(),
        tts=tts,
        vad=vad,
    )


Blocked = Callable[[str, screening.Verdict], Awaitable[None]]


class AvatarAgent(Agent):
    """Speaks sentence by sentence and sends each sentence's mouth shapes once it is voiced.
    Every reply it speaks is screened once the model has finished writing it (FR-SAF-01)."""

    def __init__(self, room: rtc.Room, *, screen: screening.Screen | None = None, language: str = "en",
                 on_blocked: Blocked | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._room = room
        self._table = visemes.load_table()
        self._screen = screen if screen and screen.configured else None
        self._language = language
        self._on_blocked = on_blocked
        self._checks: set[asyncio.Task] = set()

    def _screened(self, text: AsyncIterable[str]) -> AsyncIterable[str]:
        """Passes the reply through untouched and starts its check when the model has finished it.
        Only text about to be spoken reaches tts_node, so discarded drafts are never checked."""
        async def through() -> AsyncIterable[str]:
            parts: list[str] = []
            async for piece in text:
                parts.append(piece)
                yield piece
            reply = "".join(parts).strip()
            if self._screen and screening.worth_checking(reply):
                task = asyncio.create_task(self._check(reply))
                self._checks.add(task)
                task.add_done_callback(self._checks.discard)
        return through()

    async def _check(self, reply: str) -> None:
        verdict = await self._screen.check(reply) if self._screen else None
        if verdict is None or verdict.allowed:
            return
        logger.warning("reply blocked by screening: %s", ",".join(verdict.categories))
        try:
            await self.session.interrupt(force=True)  # cut it off if it is still playing
        except RuntimeError:
            pass  # nothing playing, or the session is closing
        # Take the reply out of the conversation so the model does not continue from it. An
        # interrupted reply is stored as the part that was spoken, a prefix of the full text.
        ctx = self.chat_ctx.copy()
        for item in reversed(ctx.items):
            spoken = (getattr(item, "text_content", None) or "").strip()
            if getattr(item, "role", None) == "assistant" and spoken and reply.startswith(spoken[:40]):
                ctx.items = [i for i in ctx.items if i is not item]
                await self.update_chat_ctx(ctx)
                break
        try:
            self.session.say(screening.safe_line(self._language))
        except RuntimeError:
            pass
        if self._on_blocked:
            await self._on_blocked(reply, verdict)

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: ModelSettings
    ) -> AsyncIterable[rtc.AudioFrame]:
        text = self._screened(text)
        if os.environ.get("VISEMES", "on") == "off":  # one TTS stream per reply, no mouth shapes
            async for frame in Agent.default.tts_node(self, text, model_settings):
                yield frame
            return
        # One TTS stream per sentence, so each sentence's audio is known exactly. The default node
        # splits the same way for TTS without streaming (blingfire, retain_format).
        sentences = tokenize.blingfire.SentenceTokenizer(retain_format=True).stream()

        async def feed() -> None:
            async for piece in text:
                sentences.push_text(piece)
            sentences.end_input()

        feeder = asyncio.create_task(feed())
        utt, seq, offset = uuid.uuid4().hex[:12], 0, 0.0
        began = None
        sends: list[asyncio.Task] = []
        # A TTS without streaming (Sunbird: 5 to 9 s a sentence) voices every sentence as soon as
        # the LLM finishes it, rather than after the previous one has played, so sentence two is
        # not a further wait. Streaming TTS keeps one sentence at a time (each starts in ~100 ms).
        prefetch = not self.session.tts.capabilities.streaming if self.session.tts else False
        planned: asyncio.Queue[tuple[str, asyncio.Task | None] | None] = asyncio.Queue()

        def voice(s: str) -> AsyncIterable[rtc.AudioFrame]:
            async def one() -> AsyncIterable[str]:
                yield s
            return Agent.default.tts_node(self, one(), model_settings)

        async def collect(s: str) -> list[rtc.AudioFrame]:
            return [frame async for frame in voice(s)]

        async def plan() -> None:
            try:
                async for token in sentences:
                    await planned.put((token.token, asyncio.create_task(collect(token.token)) if prefetch else None))
            finally:
                await planned.put(None)

        async def replay(frames: list[rtc.AudioFrame]) -> AsyncIterable[rtc.AudioFrame]:
            for frame in frames:
                yield frame

        planner = asyncio.create_task(plan())
        pending: list[asyncio.Task] = []
        try:
            while (item := await planned.get()) is not None:
                sentence, task = item
                if task:
                    pending.append(task)

                pcm: list[np.ndarray] = []
                rate = 0
                frames = replay(await task) if task else voice(sentence)
                async for frame in frames:
                    began = began or time.perf_counter()
                    data = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
                    pcm.append(data.mean(axis=1) / 32768.0)
                    rate = frame.sample_rate
                    yield frame
                if not pcm:
                    continue
                samples = np.concatenate(pcm)
                chunks = await asyncio.to_thread(
                    visemes.sentence_chunks, utt, seq, offset, sentence, samples.tolist(), rate, self._table
                )
                sent_after = time.perf_counter() - began
                logger.info("visemes utt=%s seq=%d start=%.2fs audio=%.2fs sent_after=%.2fs lead=%.2fs",
                            utt, seq, offset, len(samples) / rate, sent_after, offset - sent_after)
                sends += [asyncio.create_task(self._send(c)) for c in chunks]
                seq += len(chunks)
                offset += len(samples) / rate
            if began is not None:
                sends.append(asyncio.create_task(self._send(visemes.end_chunk(utt, seq, offset))))
        finally:
            feeder.cancel()
            planner.cancel()
            for task in pending:
                task.cancel()
            while not planned.empty():  # voiced ahead but never played (interrupted)
                item = planned.get_nowait()
                if item and item[1]:
                    item[1].cancel()
            await sentences.aclose()
            if sends:
                await asyncio.gather(*sends, return_exceptions=True)

    async def _send(self, chunk: dict) -> None:
        await self._room.local_participant.publish_data(
            json.dumps(chunk, separators=(",", ":")), reliable=True, topic=visemes.TOPIC
        )


async def end_when_used(ctx: JobContext, session: AgentSession, left_s: float, language: str) -> None:
    """Ends the call when the organisation's free live minutes run out (FR-BIL-02: stop at zero):
    the current reply finishes, the avatar says why, then the room closes."""
    await asyncio.sleep(max(0.0, left_s))
    logger.info("live allowance used up; ending the call")
    try:
        await session.interrupt()
    except RuntimeError:
        pass
    try:
        await session.say(persona.ALLOWANCE_ENDED.get(language, persona.ALLOWANCE_ENDED["en"]), allow_interruptions=False)
    except RuntimeError:
        pass
    ctx.shutdown(reason="allowance_used")


def end_when_caller_leaves(ctx: JobContext) -> None:
    """Ends the job as soon as the last caller leaves (FR-BIL-01). Without this the session ends
    only when LiveKit closes the empty room, about a minute later, and that minute is metered as
    live time: a 40 s test call was recorded as 86.8 s (2026-11-28)."""

    def on_left(_participant: Any) -> None:
        if not ctx.room.remote_participants:
            logger.info("last caller left; ending the call")
            ctx.shutdown(reason="user_left")

    ctx.room.on("participant_disconnected", on_left)


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=vad_silence())


server.setup_fnc = prewarm


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    # Sessions started through the API carry their session and persona (persona.py); the local
    # demo page's rooms do not, and keep the built-in Amara persona.
    job = persona.parse_job(ctx.job.metadata)
    store = persona.SessionStore()
    tokens = {"in": 0, "out": 0}  # LLM tokens this session, recorded at the end (FR-BIL-01)
    config: persona.PersonaConfig | None = None
    if job:
        try:
            if not store.configured:
                raise persona.PersonaUnavailable("SUPABASE_URL or SUPABASE_SECRET_KEY is not set")
            config = await store.persona(job)
        except persona.PersonaUnavailable as e:
            # Never fall back to another persona's prompt or voice for a customer's session.
            logger.error("session %s: %s", job.session_id, e)
            if store.configured:
                await store.failed(job, "persona_unavailable")
            ctx.shutdown(reason="persona_unavailable")
            return
        logger.info("session %s: persona %s (%s, %s)", job.session_id, config.name, config.language, config.tts_model)

        async def on_shutdown(reason: str) -> None:
            logger.info("session %s ended: %s", job.session_id, reason)
            # a no-op if the API already ended it
            await store.ended(job, "allowance_used" if reason == "allowance_used" else "user_left")
            await store.record_tokens(job, config.org_id if config else None, tokens["in"], tokens["out"])

        ctx.add_shutdown_callback(on_shutdown)
        end_when_caller_leaves(ctx)
    elif os.environ.get("LOCAL_PERSONA"):
        # A local test worker's stand-in persona, as a persona row in JSON (language, system_prompt,
        # greeting, voices). Rooms without an API session only; never set on the hosted agent.
        config = persona.persona_config(json.loads(os.environ["LOCAL_PERSONA"]))
        logger.info("local persona %s (%s, %s)", config.name, config.language, config.tts_model)

    session = build_session(ctx.proc.userdata["vad"], config.tts_model if config else None,
                            config.language if config else "en")

    @session.on("conversation_item_added")
    def on_item(event: ConversationItemAddedEvent) -> None:
        metrics = getattr(event.item, "metrics", None) or {}
        report = latency_report(metrics)
        if report is None:
            return
        report["role"] = event.item.role
        logger.info("turn latency %s", report)
        asyncio.create_task(
            ctx.room.local_participant.publish_data(json.dumps(report), topic=LATENCY_TOPIC)
        )

    @session.on("metrics_collected")
    def on_metrics(event: Any) -> None:
        m = getattr(event, "metrics", None)
        tokens["in"] += int(getattr(m, "prompt_tokens", 0) or 0)
        tokens["out"] += int(getattr(m, "completion_tokens", 0) or 0)

    if isinstance(session.tts, sunbird.TTS) or isinstance(session.stt, sunbird.STT):
        # Wake our own speech GPU now, so it is up a turn or two into the call; Sunbird's API
        # answers until then (sunbird.gpu). A no-op without VOICE_URL.
        sunbird.gpu.wake()

    instructions = config.instructions if config else INSTRUCTIONS
    greeting = config.greeting if config else GREETING
    options: dict[str, Any] = {}  # English keeps the framework's defaults
    if isinstance(session.tts, sunbird.TTS):
        # Every call opens with the same greeting: voice it once per container, not once per call.
        session.tts.remember(greeting)
        # Sunbird takes several seconds before a reply's audio starts; show the words as the model
        # writes them instead of holding them back until the audio plays (FR-RTS-08 captions).
        options["room_options"] = room_io.RoomOptions(text_output=room_io.TextOutputOptions(sync_transcription=False))
    language = config.language if config else "en"

    async def on_blocked(reply: str, verdict: screening.Verdict) -> None:
        if job and store.configured:  # FR-SAF-04: the hash and categories, never the words
            await store.audit(job, config.org_id if config else None, "session.reply_blocked", screening.digest(reply),
                              {"categories": list(verdict.categories), "model": verdict.model, "language": language})

    agent = AvatarAgent(ctx.room, instructions=instructions, screen=screening.Screen(), language=language,
                        on_blocked=on_blocked)
    await session.start(agent=agent, room=ctx.room, **options)
    if job:
        await store.started(job)
        if config and config.org_id:
            left = await store.live_seconds_left(config.org_id)
            if left is not None:
                cap = asyncio.create_task(end_when_used(ctx, session, left, language), name="allowance")

                async def stop_cap(_reason: str) -> None:
                    cap.cancel()

                ctx.add_shutdown_callback(stop_cap)
    # The greeting carries the AI disclosure (persona.with_disclosure), so it plays in full.
    await session.say(greeting, allow_interruptions=False)


if __name__ == "__main__":
    cli.run_app(server)
