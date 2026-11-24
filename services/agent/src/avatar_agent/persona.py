"""The persona a session serves, and the session's state in the database (FR-PER-01, UC-06).

`POST /api/v1/sessions` puts `{"session_id", "persona_id"}` in the agent dispatch metadata of the
client token. The worker reads the persona and its voice from Supabase over HTTPS (PostgREST,
service key; Postgres ports are not needed) and moves the session through its states:
waiting_for_client -> active when the agent starts, -> ended or failed when it stops. Ending
fires the session.ended webhook in the database.

Rooms started without metadata (the local demo page's /token) keep the built-in Amara persona.
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiohttp

logger = logging.getLogger("avatar-agent")

DEFAULT_TTS = "cartesia/sonic-3"
# Languages the live path can speak and hear. Luganda and Swahili run on Sunbird (sunbird.py);
# a persona in another language runs in English and says so in the log.
LIVE_LANGUAGES = {"en", "lg", "sw"}
LANGUAGE_NAMES = {"en": "English", "lg": "Luganda", "sw": "Swahili"}
GENERIC_GREETING = "Hello, I'm an AI assistant. How can I help?"

# Appended after every customer prompt, so no persona can drop them (FR-RTS-11: the avatar is
# disclosed as AI; replies must suit speech).
PLATFORM_RULES = (
    "You are speaking aloud in a live conversation. Reply in one or two short sentences of "
    "plain speech, with no lists or markdown. If you do not know something, say so instead of "
    "guessing. You are an AI: never claim to be human, and say that you are an AI if asked."
)

FINAL_STATES = "(ended,failed)"
TIMEOUT = aiohttp.ClientTimeout(total=5)


@dataclass(frozen=True)
class Job:
    session_id: str
    persona_id: str


@dataclass(frozen=True)
class PersonaConfig:
    name: str
    instructions: str
    greeting: str
    tts_model: str
    language: str


def parse_job(metadata: str | None) -> Job | None:
    """The session and persona from dispatch metadata, or None for a room without them."""
    if not metadata:
        return None
    try:
        data = json.loads(metadata)
    except ValueError:
        logger.warning("dispatch metadata is not JSON; running without a persona")
        return None
    if not isinstance(data, dict):
        return None
    session_id, persona_id = data.get("session_id"), data.get("persona_id")
    if isinstance(session_id, str) and isinstance(persona_id, str) and session_id and persona_id:
        return Job(session_id=session_id, persona_id=persona_id)
    return None


def persona_config(row: dict[str, Any]) -> PersonaConfig:
    """Agent settings from a persona row (with its voice embedded as `voices`)."""
    prompt = (row.get("system_prompt") or "").strip()
    instructions = f"{prompt}\n\n{PLATFORM_RULES}" if prompt else PLATFORM_RULES
    voice = row.get("voices") or {}
    tts = voice_model(voice)
    if voice and not tts:
        logger.warning("voice provider %r is not live yet; using %s", voice.get("provider"), DEFAULT_TTS)
    language = row.get("language") or "en"
    if language not in LIVE_LANGUAGES:
        logger.warning("persona language %r is not live yet (T1); running in English", language)
        language = "en"
    if language != "en":
        # The model may otherwise answer in English. People mix English words into Luganda and
        # Swahili, so the rule asks for the language without forbidding a borrowed word.
        name = LANGUAGE_NAMES[language]
        instructions += (f" Always reply in {name}, even when the person mixes in English words; "
                         f"English names and terms may stay as they are.")
        # Sunbird voices a whole sentence before any of it plays, and takes longer the longer it
        # is (about 5 s for 22 characters, 22 s for 91, 2026-11-24), so keep replies short.
        instructions += " Keep every reply to one short sentence of at most 12 words."
    return PersonaConfig(
        name=row.get("name") or "Assistant",
        instructions=instructions,
        greeting=(row.get("greeting") or "").strip() or GENERIC_GREETING,
        tts_model=tts or DEFAULT_TTS,
        language=language,
    )


def voice_model(voice: dict[str, Any]) -> str | None:
    """The TTS a voice row names: a LiveKit Inference model, or `sunbird/<lang>/<speaker>`
    (Sunbird speaker names are only unique within a language), else None."""
    provider, name = voice.get("provider"), voice.get("provider_voice")
    if not name:
        return None
    if provider == "livekit-inference":
        return name
    if provider == "sunbird" and voice.get("language"):
        return f"sunbird/{voice['language']}/{name}"
    return None


class PersonaUnavailable(Exception):
    """The persona is missing, disabled or unreadable: the session must not run on a default."""


class SessionStore:
    """Reads personas and writes session state through Supabase's REST API."""

    def __init__(self, url: str | None = None, key: str | None = None) -> None:
        self.url = (url or os.environ.get("SUPABASE_URL", "")).rstrip("/")
        self.key = key or os.environ.get("SUPABASE_SECRET_KEY", "")
        self._started: float | None = None

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key)

    def _headers(self) -> dict[str, str]:
        return {"apikey": self.key, "authorization": f"Bearer {self.key}", "content-type": "application/json"}

    async def persona(self, job: Job) -> PersonaConfig:
        params = {
            "id": f"eq.{job.persona_id}",
            "select": "name,language,system_prompt,greeting,status,org_id,voices(provider,provider_voice,language)",
        }
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
                async with http.get(f"{self.url}/rest/v1/personas", params=params, headers=self._headers()) as r:
                    if r.status != 200:
                        raise PersonaUnavailable(f"persona lookup answered {r.status}")
                    rows = await r.json()
                # The session must belong to the persona's organisation (the API made both).
                async with http.get(f"{self.url}/rest/v1/sessions", headers=self._headers(),
                                    params={"id": f"eq.{job.session_id}", "select": "org_id,persona_id"}) as r:
                    sessions = await r.json() if r.status == 200 else []
        except (aiohttp.ClientError, TimeoutError) as e:
            raise PersonaUnavailable(f"persona lookup failed: {e}") from e
        if not rows or rows[0].get("status") != "active":
            raise PersonaUnavailable("persona is missing or disabled")
        if not sessions or sessions[0].get("persona_id") != job.persona_id or sessions[0].get("org_id") != rows[0].get("org_id"):
            raise PersonaUnavailable("session does not match the persona")
        return persona_config(rows[0])

    async def _update(self, job: Job, fields: dict[str, Any]) -> bool:
        """Updates the session unless it has already ended. True if a row changed."""
        params = {"id": f"eq.{job.session_id}", "state": f"not.in.{FINAL_STATES}"}
        headers = {**self._headers(), "prefer": "return=representation"}
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
                async with http.patch(f"{self.url}/rest/v1/sessions", params=params, headers=headers,
                                      json=fields) as r:
                    if r.status >= 300:
                        logger.warning("session %s update answered %d: %s", job.session_id, r.status, await r.text())
                        return False
                    return bool(await r.json())
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.warning("session %s update failed: %s", job.session_id, e)
            return False

    async def started(self, job: Job) -> None:
        self._started = time.monotonic()
        await self._update(job, {"state": "active", "started_at": _now()})

    async def ended(self, job: Job, reason: str) -> None:
        active = round(time.monotonic() - self._started, 3) if self._started is not None else 0
        await self._update(job, {"state": "ended", "ended_at": _now(), "end_reason": reason, "active_seconds": active})

    async def failed(self, job: Job, reason: str) -> None:
        await self._update(job, {"state": "failed", "ended_at": _now(), "end_reason": reason})


def _now() -> str:
    return datetime.now(UTC).isoformat()
