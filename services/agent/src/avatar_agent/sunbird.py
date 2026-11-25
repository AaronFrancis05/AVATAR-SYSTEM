"""Sunbird AI speech for Luganda and Swahili (FR-VOC-01, FR-RTS-02; docs/build-plan.md T1).

Neither endpoint streams, so the agent uses them one utterance at a time: the VAD cuts the
caller's speech before it is sent for transcription, and each reply sentence is voiced whole.
Measured from the laptop on 2026-11-22 (short greetings): speech 5.7 to 9.1 s per sentence,
transcription 4.1 to 5.4 s, so a turn takes about 11 to 14 s. Sunbird's `stream` speech mode
sent nothing within 120 s, so `url` mode is used (a JSON reply with a signed link to a WAV).

Transcription replies name a storage path on Sunbird's Google Cloud, so callers' audio is kept
by Sunbird: NFR-PRV-03 legal review covers this vendor.
Docs: https://docs.sunbird.ai/api-reference/speech/speech-to-text.md and text-to-speech.md

Own GPU (ADR 0004): when VOICE_URL and VOICE_TOKEN are set, the same Sunbird models run on our
Modal deployment instead (infra/modal/voice_app.py, EU, keeps nothing). Speech then streams, so
a reply starts playing after its first ~50 ms of sound rather than after the whole sentence.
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

# Our own deployment's speakers, by Sunbird language code. Sunbird has not said which recorded
# speaker is behind each API voice name, so every voice of a language uses one speaker until IDs
# are picked by ear (ADR 0004 condition 4). Override with VOICE_SPEAKERS="lug=...,swa=...".
OWN_SPEAKERS = {"lug": "salt_lug_0001", "swa": "waxal_swa_0006"}
OWN_TIMEOUT_S = 30


def own_gpu() -> tuple[str, str] | None:
    """(base URL, token) of our own speech deployment, or None to use Sunbird's API."""
    url = os.environ.get("VOICE_URL", "").strip().rstrip("/")
    token = os.environ.get("VOICE_TOKEN", "").strip().strip('"').strip("'")
    return (url, token) if url and token else None


def own_speaker(language: str) -> str:
    chosen = dict(OWN_SPEAKERS)
    for pair in os.environ.get("VOICE_SPEAKERS", "").split(","):
        lang, _, speaker = pair.partition("=")
        if lang.strip() and speaker.strip():
            chosen[lang.strip()] = speaker.strip()
    return chosen.get(language, OWN_SPEAKERS["lug"])


def _own_url(base: str, service: str) -> str:
    """VOICE_URL is the deployment's base URL (infra/modal/voice_app.py): /ready, /speak, /hear."""
    return f"{base}/{service}"


class _Gpu:
    """Whether our own GPU is up. It scales to zero between calls (wake on call, Aaron 2026-11-25):
    a call wakes it, and Sunbird's API answers until it is ready, about 1 to 2 minutes from cold."""

    # A ready container answers in well under a second, but a new connection from Kampala through
    # Modal's ingress took over 1.5 s, which sent a call's greeting to Sunbird (2026-11-25).
    CHECK_S = 4.0
    RECHECK_S = 3.0    # while it boots, ask at most this often
    TRUST_S = 60.0     # a yes holds this long; the container stays up 5 minutes after the last call
    WAKE_S = 300.0     # how long a wake request waits for a container to boot

    def __init__(self) -> None:
        self.ready_until = 0.0
        self.checked = 0.0
        self.waking: asyncio.Task | None = None

    async def _ask(self, http: aiohttp.ClientSession, own: tuple[str, str], wait: float) -> bool:
        try:
            async with http.get(_own_url(own[0], "ready"), headers={"Authorization": f"Bearer {own[1]}"},
                                timeout=aiohttp.ClientTimeout(total=wait)) as r:
                ok = r.status == 200
        except (aiohttp.ClientError, TimeoutError):
            ok = False
        if ok:
            self.ready_until = time.monotonic() + self.TRUST_S
        return ok

    def wake(self) -> None:
        """Start a container if none is up. Only a request makes Modal start one, so this request
        waits for the boot in the background, on a session that outlives any one call."""
        own = own_gpu()
        if not own or self.ready_until > time.monotonic() or (self.waking and not self.waking.done()):
            return

        async def wait() -> None:
            began = time.perf_counter()
            ok = await self._ask(_wake_http.session(), own, self.WAKE_S)
            logger.info("own-gpu wake %s after %.1fs", "ready" if ok else "failed", time.perf_counter() - began)

        self.waking = asyncio.create_task(wait())
        _pending.add(self.waking)
        self.waking.add_done_callback(_pending.discard)

    async def ready(self, http: aiohttp.ClientSession) -> tuple[str, str] | None:
        """Our deployment if it is up now, else None (and make sure it is waking)."""
        own = own_gpu()
        if not own:
            return None
        now = time.monotonic()
        if self.ready_until > now:
            return own
        if now - self.checked >= self.RECHECK_S:
            self.checked = now
            if await self._ask(http, own, self.CHECK_S):
                return own
        self.wake()
        return None

    def down(self) -> None:
        """A call to it failed: use Sunbird's API until it answers /ready again."""
        self.ready_until = 0.0


gpu = _Gpu()


class _OwnFailed(Exception):
    """Our GPU failed before any audio was sent: the caller may still use Sunbird's API."""


def _pcm_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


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


_wake_http = _Http()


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
        if own := await gpu.ready(self._http.session()):
            try:
                return await self._recognize_own(buffer, lang, own)
            except _OwnFailed:
                gpu.down()  # this turn goes to Sunbird instead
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

    async def _recognize_own(self, buffer: AudioBuffer, lang: str, own: tuple[str, str]) -> stt.SpeechEvent:
        base, token = own
        code = {v: k for k, v in LANGUAGES.items()}.get(lang, lang)  # our endpoint takes lg, sw, en
        began = time.perf_counter()
        outcome = "failed"
        try:
            async with self._http.session().post(
                _own_url(base, "hear"), params={"language": code},
                data=rtc.combine_audio_frames(buffer).to_wav_bytes(),
                headers={"Authorization": f"Bearer {token}", "content-type": "audio/wav"},
                timeout=aiohttp.ClientTimeout(total=OWN_TIMEOUT_S),
            ) as r:
                r.raise_for_status()
                body = await r.json()
            outcome = "ok"
        except TimeoutError:
            outcome = "timed out"
            raise _OwnFailed() from None
        except aiohttp.ClientResponseError as e:
            outcome = f"HTTP {e.status}"
            raise _OwnFailed() from None
        except Exception as e:
            raise _OwnFailed() from e
        finally:
            logger.info("own-gpu hearing %s: took %.2fs", outcome, time.perf_counter() - began)
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(text=(body.get("text") or "").strip(), language=lang)],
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
        if own := await gpu.ready(t._http.session()):
            try:
                await self._run_own(output_emitter, own, cached)
                return
            except _OwnFailed:
                gpu.down()  # nothing was played yet: voice this sentence with Sunbird's API instead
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

    async def _run_own(self, output_emitter: tts.AudioEmitter, own: tuple[str, str], cached: Path | None) -> None:
        """Stream raw PCM from our own GPU into the emitter as it arrives."""
        t = self._tts
        base, token = own
        chars = len(self._input_text)
        body = {"text": self._input_text, "speaker": own_speaker(t._language)}
        began = time.perf_counter()
        first: float | None = None
        outcome = "failed"
        pcm = bytearray()
        try:
            async with t._http.session().post(
                _own_url(base, "speak"), json=body, headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=OWN_TIMEOUT_S, sock_read=OWN_TIMEOUT_S),
            ) as r:
                r.raise_for_status()
                carry = b""  # keep whole 16-bit samples
                async for chunk in r.content.iter_any():
                    data = carry + chunk
                    cut = len(data) - len(data) % 2
                    data, carry = data[:cut], data[cut:]
                    if not data:
                        continue
                    if first is None:
                        first = time.perf_counter() - began
                        output_emitter.initialize(request_id=utils.shortuuid(), sample_rate=SAMPLE_RATE,
                                                  num_channels=1, mime_type="audio/pcm")
                    output_emitter.push(data)
                    if cached:
                        pcm += data
            if first is None:
                raise _OwnFailed()  # an empty reply: let Sunbird's API voice it
            output_emitter.flush()
            outcome = "ok"
        except _OwnFailed:
            outcome = "empty"
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except Exception as e:
            outcome = "timed out" if isinstance(e, TimeoutError) else type(e).__name__
            if first is None:
                raise _OwnFailed() from e  # nothing played yet
            # Part of the sentence already played: a retry would repeat it, so fail this sentence.
            if isinstance(e, TimeoutError):
                raise APITimeoutError() from None
            if isinstance(e, aiohttp.ClientResponseError):
                raise _status_error(e) from None
            raise APIConnectionError() from e
        finally:
            # Lengths and times only: the text itself is the caller's conversation.
            logger.info("own-gpu speech %s: %d chars, first audio %.2fs, took %.2fs", outcome, chars,
                        first or 0, time.perf_counter() - began)
        if cached and pcm:
            audio = _pcm_to_wav(bytes(pcm))
            _write_whole(cached, audio)
            _background(_shared_put(t._http.session(), cached.name, audio))

    @staticmethod
    def _emit(output_emitter: tts.AudioEmitter, audio: bytes) -> None:
        output_emitter.initialize(request_id=utils.shortuuid(), sample_rate=SAMPLE_RATE, num_channels=1,
                                  mime_type="audio/wav")
        output_emitter.push(audio)
        output_emitter.flush()
