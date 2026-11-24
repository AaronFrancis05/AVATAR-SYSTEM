"""Headless client: joins a real room, plays recorded speech to the agent, measures reply time.

    cd services/agent
    uv run python ../../tools/gatebot/run.py --audio ../../tools/gatebot/audio --rounds 1

Reply time runs from the end of the recorded speech to the first agent audio heard here, so it
includes end-of-turn waiting. The worker must be running. Needs 16-bit mono WAV files.

`--persona ID` runs a stored persona (its language, voice and prompt) as the API does: it adds a
session row for the persona's organisation and puts the session and persona in the dispatch.
Luganda and Swahili replies take 10 s or more, so pass `--reply-timeout 60` for them.

Viseme timing: each chunk on the `visemes` topic is due when the reply's audio, heard here, reaches
its `start`. Lead is due time minus arrival: negative means the mouth shapes came late and the
player moved the jaw from the audio level meanwhile. Audio heard here has passed WebRTC's jitter
buffer but not a browser's output, so a browser plays it a little later still.
"""
import argparse
import asyncio
import json
import os
import statistics
import time
import uuid
import wave
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from livekit import api, rtc

RATE = 48000
FRAME = RATE // 100  # 10 ms
HEARD_RMS = 200  # above this, the agent is speaking
QUIET_S = 1.5  # this much silence ends the agent's turn
ROOT = Path(__file__).resolve().parents[2]


class Listener:
    def __init__(self):
        self.last_heard = 0.0
        self.first_heard = None
        self.latency = []
        self.said = []
        self.visemes = []

    def arm(self):
        self.first_heard = None

    def new_turn(self):
        self.arm()
        self.latency = []
        self.said = []
        self.visemes = []

    async def listen(self, track):
        async for event in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
            samples = np.frombuffer(event.frame.data, dtype=np.int16).astype(np.float32)
            if samples.size and np.sqrt(np.mean(samples**2)) > HEARD_RMS:
                now = time.perf_counter()
                self.last_heard = now
                self.first_heard = self.first_heard or now

    async def until_quiet(self, timeout):
        """Wait for the agent to start, then to finish. False if it never starts."""
        deadline = time.perf_counter() + timeout
        while self.first_heard is None:
            if time.perf_counter() > deadline:
                return False
            await asyncio.sleep(0.02)
        while time.perf_counter() - self.last_heard < QUIET_S:
            await asyncio.sleep(0.02)
        return True


def viseme_report(heard):
    """Lead of each viseme chunk against the audio heard here, for the turn's first reply."""
    if not heard.visemes or heard.first_heard is None:
        return None
    utt = heard.visemes[0][1]["utt"]
    mine = [(at, m) for at, m in heard.visemes if m["utt"] == utt]
    leads = [round((heard.first_heard + m["start"] - at) * 1000) for at, m in mine if m["w"]]
    frames = sum(len(m["w"]) for _, m in mine)
    seqs = sorted(m["seq"] for _, m in mine)
    return {"chunks": len(mine), "complete": seqs == list(range(len(seqs))) and any(m["last"] for _, m in mine),
            "first_lead_ms": leads[0] if leads else None, "worst_lead_ms": min(leads) if leads else None,
            "late": sum(1 for x in leads if x < 0), "covered_s": round(frames / mine[0][1]["fps"], 2),
            "heard_s": round(heard.last_heard - heard.first_heard, 2)}


def load_wav(path):
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise SystemExit(f"{path}: needs 16-bit mono")
        rate = wav.getframerate()
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    positions = np.arange(int(len(pcm) * RATE / rate)) * rate / RATE
    return np.interp(positions, np.arange(len(pcm)), pcm).astype(np.int16)


async def speaker(source, queue):
    """Send audio without gaps: queued speech, otherwise silence. The agent needs a steady feed."""
    silence = np.zeros(FRAME, dtype=np.int16)
    speech, position, done = None, 0, None
    while True:
        if speech is None and not queue.empty():
            speech, done = queue.get_nowait()
            position = 0
        if speech is None:
            chunk = silence
        else:
            chunk = speech[position : position + FRAME]
            position += FRAME
            if len(chunk) < FRAME:
                chunk = np.concatenate([chunk, silence[len(chunk) :]])
                speech = None
                done.set_result(time.perf_counter())
        await source.capture_frame(rtc.AudioFrame(chunk.tobytes(), RATE, 1, FRAME))


def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def persona_session(persona_id, room_name):
    """A session row for a stored persona, made with the service key as the API would; returns the
    dispatch metadata the API puts in its client token."""
    import urllib.request

    base = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1"
    key = os.environ["SUPABASE_SECRET_KEY"]
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "Prefer": "return=representation"}

    def call(method, path, body=None):
        request = urllib.request.Request(base + path, method=method, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"null")

    rows = call("GET", f"/personas?id=eq.{persona_id}&select=org_id")
    if not rows:
        raise SystemExit(f"persona {persona_id} not found")
    session_id = str(uuid.uuid4())
    call("POST", "/sessions", {"id": session_id, "org_id": rows[0]["org_id"], "persona_id": persona_id,
                               "mode": "3d", "room": room_name, "state": "waiting_for_client",
                               "end_user_ref": "gatebot"})
    return json.dumps({"session_id": session_id, "persona_id": persona_id})


async def main(args):
    load_dotenv(ROOT / ".env.local")
    url = os.environ["LIVEKIT_URL"]
    room_name = f"gatebot-{uuid.uuid4().hex[:8]}"
    metadata = persona_session(args.persona, room_name) if args.persona else ""
    token = (
        api.AccessToken()
        .with_identity("gatebot")
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .to_jwt()
    )

    room = rtc.Room()
    heard = Listener()
    tasks = set()

    @room.on("track_subscribed")
    def on_track(track, _publication, _participant):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            tasks.add(asyncio.create_task(heard.listen(track)))

    async def read_transcript(reader, sender):
        text = await reader.read_all()
        final = (reader.info.attributes or {}).get("lk.transcription_final") == "true"
        if final and text.strip():
            heard.said.append(("you" if sender == "gatebot" else "agent", text.strip(), time.perf_counter()))

    room.register_text_stream_handler(
        "lk.transcription",
        lambda reader, sender: tasks.add(asyncio.create_task(read_transcript(reader, sender))),
    )

    @room.on("data_received")
    def on_data(packet):
        if packet.topic == "latency":
            heard.latency.append(json.loads(packet.data))
        elif packet.topic == "visemes":
            heard.visemes.append((time.perf_counter(), json.loads(packet.data)))

    await room.connect(url, token)
    source = rtc.AudioSource(RATE, 1)
    track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    queue = asyncio.Queue()
    tasks.add(asyncio.create_task(speaker(source, queue)))

    lk = api.LiveKitAPI()
    dispatched = time.perf_counter()
    await lk.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(agent_name=os.environ.get("AGENT_NAME") or "avatar", room=room_name,
                                       metadata=metadata)
    )

    if not await heard.until_quiet(45 + args.reply_timeout):
        await room.disconnect()
        await lk.aclose()
        raise SystemExit("no greeting: is the worker running?")
    await asyncio.sleep(0.5)
    visemes_all = [viseme_report(heard)]
    print(f"greeting heard {heard.first_heard - dispatched:.1f} s after dispatch (includes the agent waking and "
          f"joining), visemes {visemes_all[0]}")

    clips = sorted(Path(args.audio).glob("*.wav")) * args.rounds
    replies, failed, stages = [], 0, []
    for clip in clips:
        heard.new_turn()
        finished = asyncio.get_running_loop().create_future()
        await queue.put((load_wav(clip), finished))
        speech_end = await finished
        heard.arm()  # ignore anything heard while the clip was playing
        if not await heard.until_quiet(args.reply_timeout):
            failed += 1
            print(f"{clip.name}: NO REPLY")
            continue
        reply_ms = round((heard.first_heard - speech_end) * 1000)
        replies.append(reply_ms)
        await asyncio.sleep(0.5)
        turn = {k: v for item in heard.latency for k, v in item.items() if k != "role"}
        stages.append(turn)
        print(f"{clip.name}: {reply_ms} ms {turn}")
        visemes_all.append(viseme_report(heard))
        print(f"    visemes {visemes_all[-1]}")
        for who, text, at in heard.said:
            # When the full line arrived, from the end of the recorded speech: with captions not held
            # back for the audio (Sunbird languages), the reply's text can arrive before its sound.
            print(f"    {who} (+{round((at - speech_end) * 1000)} ms): {text}")

    await room.disconnect()
    await lk.aclose()
    for task in tasks:
        task.cancel()

    print(f"\nturns {len(clips)}, replied {len(replies)}, failed {failed}")
    if replies:
        print(f"reply median {statistics.median(replies):.0f} ms, p95 {percentile(replies, 0.95)} ms")
        for stage in sorted({k for turn in stages for k in turn}):
            values = [turn[stage] for turn in stages if stage in turn]
            print(f"  {stage}: median {statistics.median(values):.0f} ms")
    got = [v for v in visemes_all if v]
    print(f"visemes: {len(got)} of {len(visemes_all)} replies, {sum(v['complete'] for v in got)} complete")
    firsts = [v["first_lead_ms"] for v in got if v["first_lead_ms"] is not None]
    if firsts:
        print(f"  first chunk lead median {statistics.median(firsts):.0f} ms, worst {min(firsts)} ms; "
              f"late chunks {sum(v['late'] for v in got)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--audio", required=True)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--persona", help="a stored persona's ID: run it as an API session would")
    parser.add_argument("--reply-timeout", type=float, default=15, help="seconds to wait for each reply")
    asyncio.run(main(parser.parse_args()))
