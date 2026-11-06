"""Headless client: joins a real room, plays recorded speech to the agent, measures reply time.

    cd services/agent
    uv run python ../../tools/gatebot/run.py --audio ../../tools/gatebot/audio --rounds 1

Reply time runs from the end of the recorded speech to the first agent audio heard here, so it
includes end-of-turn waiting. The worker must be running. Needs 16-bit mono WAV files.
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
REPLY_TIMEOUT_S = 15
ROOT = Path(__file__).resolve().parents[2]


class Listener:
    def __init__(self):
        self.last_heard = 0.0
        self.first_heard = None
        self.latency = []
        self.said = []

    def arm(self):
        self.first_heard = None

    def new_turn(self):
        self.arm()
        self.latency = []
        self.said = []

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


async def main(args):
    load_dotenv(ROOT / ".env.local")
    url = os.environ["LIVEKIT_URL"]
    room_name = f"gatebot-{uuid.uuid4().hex[:8]}"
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
            heard.said.append(("you" if sender == "gatebot" else "agent", text.strip()))

    room.register_text_stream_handler(
        "lk.transcription",
        lambda reader, sender: tasks.add(asyncio.create_task(read_transcript(reader, sender))),
    )

    @room.on("data_received")
    def on_data(packet):
        if packet.topic == "latency":
            heard.latency.append(json.loads(packet.data))

    await room.connect(url, token)
    source = rtc.AudioSource(RATE, 1)
    track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    queue = asyncio.Queue()
    tasks.add(asyncio.create_task(speaker(source, queue)))

    lk = api.LiveKitAPI()
    await lk.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(agent_name="avatar", room=room_name)
    )

    if not await heard.until_quiet(45):
        await room.disconnect()
        await lk.aclose()
        raise SystemExit("no greeting: is the worker running?")
    print("greeting heard")

    clips = sorted(Path(args.audio).glob("*.wav")) * args.rounds
    replies, failed, stages = [], 0, []
    for clip in clips:
        heard.new_turn()
        finished = asyncio.get_running_loop().create_future()
        await queue.put((load_wav(clip), finished))
        speech_end = await finished
        heard.arm()  # ignore anything heard while the clip was playing
        if not await heard.until_quiet(REPLY_TIMEOUT_S):
            failed += 1
            print(f"{clip.name}: NO REPLY")
            continue
        reply_ms = round((heard.first_heard - speech_end) * 1000)
        replies.append(reply_ms)
        await asyncio.sleep(0.5)
        turn = {k: v for item in heard.latency for k, v in item.items() if k != "role"}
        stages.append(turn)
        print(f"{clip.name}: {reply_ms} ms {turn}")
        for who, text in heard.said:
            print(f"    {who}: {text}")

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--audio", required=True)
    parser.add_argument("--rounds", type=int, default=1)
    asyncio.run(main(parser.parse_args()))
