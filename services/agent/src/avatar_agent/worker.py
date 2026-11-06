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
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    cli,
    inference,
)
from livekit.plugins import silero

from avatar_agent.llm_provider import build_llm

load_dotenv(Path(__file__).resolve().parents[4] / ".env.local")

AGENT_NAME = "avatar"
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


def build_session(vad: silero.VAD) -> AgentSession:
    return AgentSession(
        stt=inference.STT(os.environ.get("ASR_PROVIDER", "deepgram/nova-3"), language="en"),
        llm=build_llm(),
        tts=inference.TTS(os.environ.get("TTS_PROVIDER", "cartesia/sonic-3")),
        vad=vad,
    )


server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    session = build_session(ctx.proc.userdata["vad"])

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

    await session.start(agent=Agent(instructions=INSTRUCTIONS), room=ctx.room)
    await session.say(GREETING)


if __name__ == "__main__":
    cli.run_app(server)
