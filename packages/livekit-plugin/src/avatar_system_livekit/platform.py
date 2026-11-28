"""The platform side of a plugin call: register it, read the persona, end it (REST API v1).

Every call is a session of mode audio_to_video, so the platform checks the persona and its consent,
refuses the call when the month's minutes are used up (HTTP 402) and meters it when it ends.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import aiohttp

DEFAULT_BASE_URL = "https://avatars.remwa.tech"
TIMEOUT = aiohttp.ClientTimeout(total=10)

# Said first in every call unless the greeting already says it is an AI (FR-RTS-11, NFR-CMP-02).
# The same lines as the hosted agent (services/agent persona.py); Luganda and Swahili still need a
# native speaker's check.
DISCLOSURES = {
    "en": "You're speaking with an AI assistant.",
    "lg": "Oyogera n'omuyambi wa AI.",
    "sw": "Unazungumza na msaidizi wa AI.",
}
_SAYS_AI = re.compile(r"\bA\.?I\b|artificial intelligence", re.IGNORECASE)


def with_disclosure(greeting: str, language: str = "en") -> str:
    """The greeting, opened with an AI disclosure unless it already makes one."""
    if _SAYS_AI.search(greeting):
        return greeting
    return f"{DISCLOSURES.get(language, DISCLOSURES['en'])} {greeting}".strip()


class PlatformError(Exception):
    """The platform refused the call; `status` is the HTTP status (402: minutes used up)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.message = status, code, message


@dataclass
class PlatformSession:
    id: str
    persona_id: str
    name: str
    language: str
    greeting: str | None


class AvatarPlatform:
    """A small client for the endpoints the plugin needs. The API key stays on your server."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL) -> None:
        if not api_key.startswith(("av_test_", "av_live_")):
            raise ValueError("api_key must be an av_test_ or av_live_ key from the dashboard")
        self.base_url = base_url.rstrip("/")
        self._headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}

    async def _call(self, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
            async with http.request(method, f"{self.base_url}/api/v1{path}", headers=self._headers, json=body) as r:
                data = await r.json(content_type=None) if r.content_length != 0 else {}
                if r.status >= 300:
                    err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
                    raise PlatformError(r.status, err.get("code", "error"), err.get("message", str(data)[:200]))
                return data

    async def start(self, persona_id: str, room: str | None = None, end_user_ref: str | None = None) -> PlatformSession:
        """Registers the call (the meter runs from now) and reads the persona it speaks as."""
        persona = await self._call("GET", f"/personas/{persona_id}")
        body: dict[str, Any] = {"persona_id": persona_id, "mode": "audio_to_video"}
        if room:
            body["room"] = room[:200]
        if end_user_ref:
            body["end_user_ref"] = end_user_ref
        row = await self._call("POST", "/sessions", body)
        return PlatformSession(id=row["id"], persona_id=persona_id, name=persona.get("name", ""),
                               language=persona.get("language") or "en", greeting=persona.get("greeting"))

    async def end(self, session_id: str) -> dict[str, Any]:
        """Ends the call; the platform records its length. Safe to call twice."""
        return await self._call("POST", f"/sessions/{session_id}/end")
