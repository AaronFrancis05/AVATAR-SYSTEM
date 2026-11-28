"""Give your own LiveKit agent a Remwa 3D avatar (FR-DEV-02).

    from avatar_system_livekit import AvatarAgent, start_avatar

    async def entrypoint(ctx: JobContext):
        session = AgentSession(stt=..., llm=..., tts=...)          # your own pipeline
        call = await start_avatar(ctx, persona_id="...", api_key=os.environ["REMWA_API_KEY"])
        await session.start(agent=AvatarAgent(instructions="..."), room=ctx.room)
        await session.say(call.greeting("Hello, how can I help?"), allow_interruptions=False)

`start_avatar` registers the call with the platform (a session of mode audio_to_video: the persona
and its consent are checked, the month's minutes are enforced with HTTP 402, and the call is metered)
and ends it when the job shuts down. `AvatarAgent` voices each sentence on its own TTS stream and
sends that sentence's mouth shapes to the room on the `visemes` topic, which the web SDK, the widget
(apps/widget) and @avatar/player turn into the 3D avatar's mouth. `call.greeting()` opens the
greeting with an AI disclosure in the persona's language unless it already says it is an AI; use it
for the first thing the agent says (FR-RTS-11).

The avatar is drawn in the browser, so nothing here sends video: "audio to video" means your agent's
audio drives the avatar the browser shows.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterable
from dataclasses import dataclass

import numpy as np
from livekit import rtc
from livekit.agents import Agent, JobContext, ModelSettings, tokenize

from . import visemes
from .platform import AvatarPlatform, PlatformError, PlatformSession, with_disclosure

__all__ = ["AvatarAgent", "AvatarCall", "AvatarPlatform", "PlatformError", "start_avatar", "with_disclosure"]
logger = logging.getLogger("avatar_system_livekit")


@dataclass
class AvatarCall:
    platform: AvatarPlatform
    session: PlatformSession

    def greeting(self, text: str | None = None) -> str:
        """Your greeting (or the persona's), opened with the AI disclosure when it lacks one."""
        return with_disclosure(text or self.session.greeting or "", self.session.language)

    async def end(self) -> None:
        await self.platform.end(self.session.id)


async def start_avatar(ctx: JobContext, *, persona_id: str, api_key: str, base_url: str | None = None,
                       end_user_ref: str | None = None) -> AvatarCall:
    """Registers this job's call with the platform and ends it when the job shuts down. Raises
    PlatformError when the platform refuses (402: the month's minutes are used up)."""
    platform = AvatarPlatform(api_key, base_url) if base_url else AvatarPlatform(api_key)
    session = await platform.start(persona_id, room=ctx.room.name or None, end_user_ref=end_user_ref)
    call = AvatarCall(platform, session)
    logger.info("avatar session %s for persona %s (%s)", session.id, session.name, session.language)

    async def on_shutdown(reason: str) -> None:
        try:
            await call.end()
        except Exception as e:  # noqa: BLE001 - a failed end is logged; the platform's sweep is not relied on
            logger.warning("ending avatar session %s failed: %s", session.id, e)

    ctx.add_shutdown_callback(on_shutdown)
    return call


class AvatarAgent(Agent):
    """An Agent whose speech also drives the avatar's mouth. Subclass it as you would Agent; if you
    override tts_node, call `super().tts_node(...)` so the mouth shapes are still sent."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._table = visemes.load_table()

    async def _send(self, chunk: dict) -> None:
        try:
            room = self.session.room_io.room
        except RuntimeError:  # a session started without a room (console mode, tests): no one to show
            return
        await room.local_participant.publish_data(json.dumps(chunk, separators=(",", ":")), reliable=True,
                                                  topic=visemes.TOPIC)

    async def tts_node(self, text: AsyncIterable[str], model_settings: ModelSettings) -> AsyncIterable[rtc.AudioFrame]:
        # One TTS stream per sentence, so each sentence's audio is known exactly and its text can be
        # spread over it (the TTS gives no word timings).
        sentences = tokenize.blingfire.SentenceTokenizer(retain_format=True).stream()

        async def feed() -> None:
            async for piece in text:
                sentences.push_text(piece)
            sentences.end_input()

        feeder = asyncio.create_task(feed())
        utt, seq, offset, began = uuid.uuid4().hex[:12], 0, 0.0, None
        sends: list[asyncio.Task] = []

        async def one(s: str) -> AsyncIterable[str]:
            yield s

        try:
            async for token in sentences:
                sentence = token.token
                pcm: list[np.ndarray] = []
                rate = 0
                async for frame in Agent.default.tts_node(self, one(sentence), model_settings):
                    began = began or time.perf_counter()
                    data = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
                    pcm.append(data.mean(axis=1) / 32768.0)
                    rate = frame.sample_rate
                    yield frame
                if not pcm:
                    continue
                samples = np.concatenate(pcm)
                chunks = await asyncio.to_thread(visemes.sentence_chunks, utt, seq, offset, sentence,
                                                 samples.tolist(), rate, self._table)
                sends += [asyncio.create_task(self._send(c)) for c in chunks]
                seq += len(chunks)
                offset += len(samples) / rate
            if began is not None:
                sends.append(asyncio.create_task(self._send(visemes.end_chunk(utt, seq, offset))))
        finally:
            feeder.cancel()
            await sentences.aclose()
            if sends:
                await asyncio.gather(*sends, return_exceptions=True)
