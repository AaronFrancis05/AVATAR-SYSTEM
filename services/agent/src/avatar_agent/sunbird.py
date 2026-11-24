"""Sunbird AI speech for Luganda and Swahili (FR-VOC-01, FR-RTS-02; docs/build-plan.md T1).

Neither endpoint streams, so the agent uses them one utterance at a time: the VAD cuts the
caller's speech before it is sent for transcription, and each reply sentence is voiced whole.
Measured from the laptop on 2026-11-22 (short greetings): speech 5.7 to 9.1 s per sentence,
transcription 4.1 to 5.4 s, so a turn takes about 11 to 14 s. Sunbird's `stream` speech mode
sent nothing within 120 s, so `url` mode is used (a JSON reply with a signed link to a WAV).

Transcription replies name a storage path on Sunbird's Google Cloud, so callers' audio is kept
by Sunbird: NFR-PRV-03 legal review covers this vendor.
Docs: https://docs.sunbird.ai/api-reference/speech/speech-to-text.md and text-to-speech.md
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import tempfile
import time
from pathlib import Path

import aiohttp
from livekit import rtc
from livekit.agents import (
    APIConnectionError,
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    stt,
    tts,
    utils,
)
from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import AudioBuffer

BASE = "https://api.sunbird.ai"
SAMPLE_RATE = 24000  # Orpheus-3B output, 16-bit mono WAV (checked 2026-11-22)
# Our ISO 639-1 persona codes to Sunbird's ISO 639-3 codes.
LANGUAGES = {"lg": "lug", "sw": "swa", "en": "eng"}
# A hung request is worse than a failed one: the caller hears nothing, and the framework retries.
# Slowest answers seen: 9.6 s for speech, 5.4 s for transcription, which also hung twice in a
# row on 2026-11-24 before answering on the third try. In the agent on 2026-11-24 both sentences
# of a reply, sent at once, ran past 20 s, so speech gets 45 s and one request at a time.
SPEECH_TIMEOUT_S = 45
TRANSCRIBE_TIMEOUT_S = 15

logger = logging.getLogger("avatar-agent")


def sunbird_language(code: str) -> str:
    """Sunbird's code for a persona language ("lg" -> "lug"); three-letter codes pass through."""
    code = code.lower()
    return LANGUAGES.get(code, code)


def _key() -> str:
    key = os.environ.get("SUNBIRD_KEY", "").strip().strip('"').strip("'")
    if not key:
        raise APIConnectionError("SUNBIRD_KEY is not set")
    return key


def _status_error(e: aiohttp.ClientResponseError) -> APIStatusError:
    return APIStatusError(message=f"Sunbird answered {e.status}", status_code=e.status, request_id=None, body=None)


# Greeting audio shared by every agent container: a private Supabase Storage bucket
# (20261124120000_voice_cache_bucket.sql). A fresh container's first greeting otherwise waits on
# Sunbird, which once took over 90 s on a just-started agent (2026-11-24). Greetings only: they are
# persona settings, never what a caller said.
SHARED_BUCKET = "voice-cache"
SHARED_TIMEOUT = aiohttp.ClientTimeout(total=5)
_pending: set[asyncio.Task] = set()


def _shared_target(name: str) -> tuple[str, dict[str, str]] | None:
    url, key = os.environ.get("SUPABASE_URL", "").rstrip("/"), os.environ.get("SUPABASE_SECRET_KEY", "")
    if not url or not key:
        return None
    return f"{url}/storage/v1/object/{SHARED_BUCKET}/{name}", {"apikey": key, "authorization": f"Bearer {key}"}


async def _shared_get(http: aiohttp.ClientSession, name: str) -> bytes | None:
    target = _shared_target(name)
    if not target:
        return None
    try:
        async with http.get(target[0], headers=target[1], timeout=SHARED_TIMEOUT) as r:
            return await r.read() if r.status == 200 else None
    except (aiohttp.ClientError, TimeoutError) as e:
        logger.warning("shared voice store read failed: %s", type(e).__name__)
        return None


async def _shared_put(http: aiohttp.ClientSession, name: str, audio: bytes) -> None:
    target = _shared_target(name)
    if not target:
        return
    headers = {**target[1], "content-type": "audio/wav", "x-upsert": "true"}
    try:
        async with http.post(target[0], data=audio, headers=headers, timeout=SHARED_TIMEOUT) as r:
            if r.status >= 300:
                logger.warning("shared voice store write answered %d", r.status)
    except (aiohttp.ClientError, TimeoutError) as e:
        logger.warning("shared voice store write failed: %s", type(e).__name__)


def _background(job) -> None:
    task = asyncio.create_task(job)
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def _write_whole(path: Path, audio: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".part").write_bytes(audio)
    path.with_suffix(".part").replace(path)  # whole file or none


class _Http:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None

    def session(self) -> aiohttp.ClientSession:
        # Our own session, not the job's shared one: inside the agent, every Sunbird call through
        # that session timed out on 2026-11-24 while the same calls answered in 4 to 10 s from a
        # plain session. The shared one keeps idle connections for 120 s instead of 15 s.
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()


class STT(stt.STT):
    """Whole-utterance transcription with Sunbird's Whisper fine-tune. The language must be
    given: Sunbird says its automatic detection is unreliable for African languages."""

    def __init__(self, *, language: str) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self._language = sunbird_language(language)
        self._http = _Http()

    @property
    def model(self) -> str:
        return "sunbird-faster-whisper-51"

    @property
    def provider(self) -> str:
        return "sunbird"

    async def _recognize_impl(
        self,
        buffer: AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions,
    ) -> stt.SpeechEvent:
        lang = sunbird_language(language) if isinstance(language, str) and language else self._language
        form = aiohttp.FormData()
        form.add_field("language", lang)
        form.add_field("audio", rtc.combine_audio_frames(buffer).to_wav_bytes(), filename="speech.wav",
                       content_type="audio/wav")
        try:
            async with self._http.session().post(
                f"{BASE}/tasks/audio/transcriptions", data=form,
                headers={"Authorization": f"Bearer {_key()}"},
                timeout=aiohttp.ClientTimeout(total=TRANSCRIBE_TIMEOUT_S, sock_connect=conn_options.timeout),
            ) as r:
                r.raise_for_status()
                body = await r.json()
        except TimeoutError:
            raise APITimeoutError() from None
        except aiohttp.ClientResponseError as e:
            raise _status_error(e) from None
        except Exception as e:
            raise APIConnectionError() from e
        text = (body.get("audio_transcription") or "").strip()
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(text=text, language=lang)],
        )

    async def aclose(self) -> None:
        await self._http.close()


class TTS(tts.TTS):
    """One sentence at a time with Sunbird's Orpheus-3B voices (named per language)."""

    def __init__(self, *, language: str, voice: str) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=SAMPLE_RATE, num_channels=1)
        self._language = sunbird_language(language)
        self._voice = voice
        self._http = _Http()
        # One Sunbird speech request in flight per session: the agent still voices the next
        # sentence while this one plays, but never sends a burst to Sunbird's queue.
        self._one_at_a_time = asyncio.Semaphore(1)
        self._remembered: set[str] = set()

    def remember(self, text: str) -> None:
        """Keep this text's audio on disk once voiced, for the life of the container: for a
        persona's greeting, which opens every call (about 9 s to voice). Only texts named here are
        kept, never what a caller said or the replies to it."""
        self._remembered.add(text.strip())

    def _cached(self, text: str) -> Path | None:
        # The agent voices a greeting sentence by sentence, so any part of a remembered text counts.
        piece = text.strip()
        if not piece or not any(piece in kept for kept in self._remembered):
            return None
        folder = Path(os.environ.get("SUNBIRD_CACHE_DIR") or Path(tempfile.gettempdir()) / "sunbird-cache")
        key = hashlib.sha256(f"{self._language}|{self._voice}|{text.strip()}".encode()).hexdigest()[:32]
        return folder / f"{key}.wav"

    @property
    def model(self) -> str:
        return f"sunbird-orpheus/{self._language}/{self._voice}"

    @property
    def provider(self) -> str:
        return "sunbird"

    def synthesize(self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
                   ) -> ChunkedStream:
        return ChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    async def aclose(self) -> None:
        await self._http.close()


class ChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: TTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._tts: TTS = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        t = self._tts
        cached = t._cached(self._input_text)
        if cached and cached.exists():
            logger.info("sunbird speech cached: %d chars", len(self._input_text))
            self._emit(output_emitter, cached.read_bytes())
            return
        if cached:
            stored = await _shared_get(t._http.session(), cached.name)
            if stored:
                logger.info("sunbird speech from shared store: %d chars", len(self._input_text))
                _write_whole(cached, stored)
                self._emit(output_emitter, stored)
                return
        body = {"text": self._input_text, "language": t._language, "voice": t._voice, "response_mode": "url"}
        timeout = aiohttp.ClientTimeout(total=SPEECH_TIMEOUT_S, sock_connect=self._conn_options.timeout)
        http = t._http.session()
        chars = len(self._input_text)
        asked = time.perf_counter()
        async with t._one_at_a_time:
            began = time.perf_counter()
            outcome = "failed"
            try:
                async with http.post(f"{BASE}/tasks/audio/speech", json=body, timeout=timeout,
                                     headers={"Authorization": f"Bearer {_key()}"}) as r:
                    r.raise_for_status()
                    link = (await r.json())["audio_url"]
                # A signed storage link: our key is not sent with it.
                async with http.get(link, timeout=timeout) as r:
                    r.raise_for_status()
                    audio = await r.read()
                outcome = "ok"
            except TimeoutError:
                outcome = "timed out"
                raise APITimeoutError() from None
            except aiohttp.ClientResponseError as e:
                outcome = f"HTTP {e.status}"
                raise _status_error(e) from None
            except asyncio.CancelledError:
                outcome = "cancelled"  # the caller spoke again, so this reply was dropped
                raise
            except Exception as e:
                raise APIConnectionError() from e
            finally:
                # Lengths and times only: the text itself is the caller's conversation.
                logger.info("sunbird speech %s: %d chars, queued %.1fs, took %.1fs", outcome, chars,
                            began - asked, time.perf_counter() - began)
        if cached:
            _write_whole(cached, audio)
            # Other containers (a woken or new agent) fetch it from here instead of waiting on Sunbird.
            _background(_shared_put(t._http.session(), cached.name, audio))
        self._emit(output_emitter, audio)

    @staticmethod
    def _emit(output_emitter: tts.AudioEmitter, audio: bytes) -> None:
        output_emitter.initialize(request_id=utils.shortuuid(), sample_rate=SAMPLE_RATE, num_channels=1,
                                  mime_type="audio/wav")
        output_emitter.push(audio)
        output_emitter.flush()
