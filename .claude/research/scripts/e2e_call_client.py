"""Headless call test: acts like the browser. Plays a WAV into /api/offer, records the bot's audio,
prints captions, speaking events and feedback cards with timestamps.

    uvicorn backend.app.main:app --port 8765 &
    python .claude/research/scripts/e2e_call_client.py http://localhost:8765/api/offer learner.wav bot.wav 45 [END_AT]

END_AT (optional): seconds after which the client sends `end_call`, like the End button, and waits
for the `call_summary`.
COOKIE (env, optional): Cookie header for a signed-in call, e.g. "better-auth.session_token=...".

Make learner.wav (7 s silence, a sentence with mistakes, then silence):
    say -v Rishi -r 150 -o turn.aiff "Yesterday I go to office and, umm, the meeting was very much long."
    ffmpeg -f lavfi -t 7 -i anullsrc=r=48000:cl=mono -i turn.aiff -f lavfi -t 16 -i anullsrc=r=48000:cl=mono \
      -filter_complex "[1:a]aresample=48000,aformat=channel_layouts=mono[s];[0:a][s][2:a]concat=n=3:v=0:a=1" \
      -ar 48000 -ac 1 learner.wav
"""
import asyncio
import json
import os
import sys
import time
import uuid

import aiohttp
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaPlayer, MediaRecorder

EVENTS = {"user-started-speaking", "user-stopped-speaking", "bot-started-speaking",
          "bot-stopped-speaking", "error", "bot-ready"}


async def main(url: str, wav: str, out: str, secs: float, end_at: float | None = None) -> None:
    pc = RTCPeerConnection()
    pc.addTrack(MediaPlayer(wav).audio)
    recorder = MediaRecorder(out)
    t0 = time.monotonic()

    def log(tag: str, text) -> None:
        print(f"[{time.monotonic() - t0:5.1f}s] {tag:7} {text}", flush=True)

    @pc.on("track")
    def on_track(track):
        if track.kind == "audio":
            recorder.addTrack(track)

    dc = pc.createDataChannel("chat", ordered=True)

    @dc.on("open")
    def on_open():
        dc.send(json.dumps({"label": "rtvi-ai", "type": "client-ready", "id": uuid.uuid4().hex[:8],
                            "data": {"version": "2.4.0", "about": {"library": "e2e-test"}}}))

    @dc.on("message")
    def on_message(raw):
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        kind, data = msg.get("type"), msg.get("data") or {}
        if kind == "server-message":
            log("SERVER", json.dumps(data, ensure_ascii=False))
        elif kind == "user-transcription" and data.get("final"):
            log("USER", data["text"])
        elif kind == "bot-tts-text":         # what the bot speaks (bot-transcription misses TTS-only lines)
            log("BOT", data["text"])
        elif kind in EVENTS:
            log(kind, data or "")

    await pc.setLocalDescription(await pc.createOffer())
    async with aiohttp.ClientSession() as session:
        headers = {"Cookie": os.environ["COOKIE"]} if os.getenv("COOKIE") else {}
        resp = await session.post(url, headers=headers, json={
            "sdp": pc.localDescription.sdp, "type": "offer",
            "requestData": {"scenario": "office", "level": "intermediate"}})
        answer = await resp.json()
        if resp.status != 200:
            log("OFFER", f"{resp.status} {answer}")
            return
    await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type=answer["type"]))
    await recorder.start()
    if end_at:
        await asyncio.sleep(end_at)
        log("CLIENT", "end_call")
        dc.send(json.dumps({"label": "rtvi-ai", "type": "client-message", "id": uuid.uuid4().hex[:8],
                            "data": {"t": "end_call", "d": None}}))
        await asyncio.sleep(max(secs - end_at, 0))
    else:
        await asyncio.sleep(secs)
    await recorder.stop()
    await pc.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 40,
                     float(sys.argv[5]) if len(sys.argv) > 5 else None))
