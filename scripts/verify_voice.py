"""End-to-end check of the voice pipeline, mirroring what the browser sends.

Streams a WAV file as raw PCM16 frames over the real WebSocket, the same way
web/lib/audio.js does, and reports every message that comes back.

    uv run python scripts/verify_voice.py path/to/clip.wav [--url ws://...]
"""

import argparse
import asyncio
import base64
import json
import sys
import wave
from pathlib import Path

from websockets.asyncio.client import connect

FRAME_MS = 20
LEADING_SILENCE_S = 1.0
TRAILING_SILENCE_S = 2.0


def load_pcm(path: Path, sample_rate: int) -> bytes:
    with wave.open(str(path), "rb") as wav_file:
        if wav_file.getframerate() != sample_rate or wav_file.getnchannels() != 1:
            raise SystemExit(f"{path} must be mono {sample_rate}Hz PCM16")
        return wav_file.readframes(wav_file.getnframes())


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("clip", type=Path)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/voice/realtime")
    parser.add_argument("--save", type=Path, help="write the returned TTS audio here")
    args = parser.parse_args()

    pcm = load_pcm(args.clip, 16000)
    frame_bytes = 16000 * FRAME_MS // 1000 * 2
    silence = b"\x00" * frame_bytes

    async with connect(args.url, max_size=None) as socket:
        ready = json.loads(await socket.recv())
        print(f"<- {ready}")
        if ready.get("type") != "ready":
            print("socket did not report ready", file=sys.stderr)
            return 1

        async def send_audio() -> None:
            for _ in range(int(LEADING_SILENCE_S * 1000 / FRAME_MS)):
                await socket.send(silence)
            for offset in range(0, len(pcm), frame_bytes):
                await socket.send(pcm[offset : offset + frame_bytes])
                await asyncio.sleep(FRAME_MS / 1000)
            for _ in range(int(TRAILING_SILENCE_S * 1000 / FRAME_MS)):
                await socket.send(silence)
                await asyncio.sleep(FRAME_MS / 1000)

        async def read_replies() -> None:
            while True:
                payload = json.loads(await socket.recv())
                kind = payload.get("type")
                if kind == "response_audio":
                    audio = base64.b64decode(payload["audio_base64"])
                    print(f"<- response_audio  {len(audio)} bytes  {payload.get('media_type')}")
                    if args.save:
                        args.save.write_bytes(audio)
                        print(f"   saved -> {args.save}")
                elif kind == "response_text":
                    print(f"<- response_text   {payload['text']}")
                elif kind == "transcript":
                    print(f"<- transcript      accepted={payload.get('accepted')} {payload.get('text')!r}")
                elif kind == "ignored":
                    print(f"<- ignored         reason={payload.get('reason')}")
                elif kind == "error":
                    print(f"<- error           {payload.get('message')}", file=sys.stderr)
                    return
                else:
                    print(f"<- {kind}          {json.dumps(payload)}")

        await asyncio.gather(send_audio(), read_replies())

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
