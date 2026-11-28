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
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import aiohttp

logger = logging.getLogger("avatar-agent")

DEFAULT_TTS = "cartesia/sonic-3"
# Languages the live path can speak and hear. Luganda and Swahili run on Sunbird (sunbird.py);
# a persona in another language runs in English and says so in the log.
LIVE_LANGUAGES = {"en", "lg", "sw"}
LANGUAGE_NAMES = {"en": "English", "lg": "Luganda", "sw": "Swahili"}
GENERIC_GREETING = "Hello, I'm an AI assistant. How can I help?"
# Spoken before a greeting that does not already say it is an AI (FR-RTS-11, NFR-CMP-02: EU AI Act
# Art. 50(1), disclose at the start). The Luganda and Swahili lines still need a native speaker's check.
DISCLOSURES = {
    "en": "You're speaking with an AI assistant.",
    "lg": "Oyogera n'omuyambi wa AI.",
    "sw": "Unazungumza na msaidizi wa AI.",
}
# Said when the organisation's free live minutes run out mid-call (FR-BIL-02). The Luganda and
# Swahili lines still need a native speaker's check.
ALLOWANCE_ENDED = {
    "en": "This account has used its free minutes for this month, so the call ends here. Goodbye.",
    "lg": "Akawunti eno ekozesezza eddakiika zaayo ez'obwereere ez'omwezi guno, n'olwekyo essimu ekoma wano. Weeraba.",
    "sw": "Akaunti hii imetumia dakika zake za bure za mwezi huu, kwa hivyo simu inaishia hapa. Kwaheri.",
}
_SAYS_AI = re.compile(r"\bA\.?I\b|artificial intelligence", re.IGNORECASE)


def with_disclosure(greeting: str, language: str) -> str:
    """The greeting, opened with an AI disclosure unless it already makes one."""
    if _SAYS_AI.search(greeting):
        return greeting
    return f"{DISCLOSURES.get(language, DISCLOSURES['en'])} {greeting}".strip()

# Appended after every customer prompt, so no persona can drop them (FR-RTS-11: the avatar is
# disclosed as AI; replies must suit speech).
# The facts rule: a clinic persona with no hours in its prompt gave invented opening times in 3 of
# 10 English replies, and in live Luganda calls, under "say so instead of guessing" alone (2026-11-24).
PLATFORM_RULES = (
    "You are speaking aloud in a live conversation. Reply in one or two short sentences of "
    "plain speech, with no lists or markdown. If you do not know something, say so instead of "
    "guessing. Never state a time, day, date, price, phone number, address or name unless it is "
    "written in these instructions; if someone asks for one that is not, say you do not have it and "
    "suggest they ask the staff. You are an AI: never claim to be human, and say that you are an AI "
    "if asked."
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
    org_id: str | None = None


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


# The pilot's customers are in Uganda and Kenya, both on East Africa Time (UTC+3, no summer time).
EAT = timezone(timedelta(hours=3), "EAT")


def today_line(now: datetime | None = None) -> str:
    """Today's day and date for the model, which otherwise cannot tell whether "tomorrow" is a
    working day and so would not give hours it was told (2026-11-24)."""
    day = (now or datetime.now(UTC)).astimezone(EAT)
    return f" Today is {day:%A} {day.day} {day:%B %Y}, East Africa Time."


def persona_config(row: dict[str, Any], now: datetime | None = None) -> PersonaConfig:
    """Agent settings from a persona row (with its voice embedded as `voices`)."""
    prompt = (row.get("system_prompt") or "").strip()
    instructions = (f"{prompt}\n\n{PLATFORM_RULES}" if prompt else PLATFORM_RULES) + today_line(now)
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
        # The model converts clock times and days badly in these languages: Saturday came out as
        # "Lwokuna" (Thursday) and 8:00 as "saa nane" (2 a.m. in Swahili time), 2026-11-24.
        instructions += (" Copy times, days and amounts exactly as they are written in these "
                         "instructions, for example 8:00 or 20,000, instead of converting them.")
    return PersonaConfig(
        name=row.get("name") or "Assistant",
        instructions=instructions,
        greeting=with_disclosure((row.get("greeting") or "").strip() or GENERIC_GREETING, language),
        tts_model=tts or DEFAULT_TTS,
        language=language,
        org_id=row.get("org_id"),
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

    async def live_seconds_left(self, org_id: str) -> float | None:
        """This month's live seconds left for the organisation (20261128090000_metering.sql); None
        when there is no limit or the allowance cannot be read (the call then runs without a cap,
        and the database still refuses the next session once usage is recorded)."""
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
                async with http.post(f"{self.url}/rest/v1/rpc/org_allowance", headers=self._headers(),
                                     json={"org": org_id}) as r:
                    if r.status != 200:
                        logger.warning("allowance lookup answered %d", r.status)
                        return None
                    data = await r.json()
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.warning("allowance lookup failed: %s", e)
            return None
        left = (data or {}).get("live_left_s")
        return None if left is None else float(left)

    async def record_tokens(self, job: Job, org_id: str | None, tokens_in: int, tokens_out: int) -> None:
        """LLM tokens for the session (FR-BIL-01). Live seconds are recorded by the database."""
        rows = [{"org_id": org_id, "session_id": job.session_id, "kind": kind, "quantity": n}
                for kind, n in (("llm_tokens_in", tokens_in), ("llm_tokens_out", tokens_out)) if n > 0]
        if not org_id or not rows:
            return
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
                async with http.post(f"{self.url}/rest/v1/usage_events", headers=self._headers(), json=rows) as r:
                    if r.status >= 300:
                        logger.warning("session %s token usage answered %d: %s", job.session_id, r.status, await r.text())
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.warning("session %s token usage failed: %s", job.session_id, e)

    async def audit(self, job: Job, org_id: str | None, action: str, input_hash: str, details: dict[str, Any]) -> None:
        """An append-only audit event about this session (FR-SAF-04). Never the spoken text itself."""
        row = {"org_id": org_id, "actor": "system:live-agent", "action": action, "object_type": "session",
               "object_id": job.session_id, "input_hash": input_hash, "details": details}
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
                async with http.post(f"{self.url}/rest/v1/audit_events", headers=self._headers(), json=row) as r:
                    if r.status >= 300:
                        logger.warning("session %s audit answered %d: %s", job.session_id, r.status, await r.text())
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.warning("session %s audit failed: %s", job.session_id, e)


def _now() -> str:
    return datetime.now(UTC).isoformat()
