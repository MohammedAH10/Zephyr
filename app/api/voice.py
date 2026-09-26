"""Voice transport.

The message contract here is fixed by web/lib/voice.js, which must not change:
the browser streams PCM16 audio, and reacts to `ready`, `speech_ended`,
`transcript`, `ignored`, `response_text`, `response_audio` and `error`.
"""

import asyncio
import json
import logging

import httpx
from fastapi import APIRouter, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from app.config import settings
from app.voice import llm, stt, tts
from app.voice.session import VoiceSession
from app.voice.vad import TurnDetector

router = APIRouter(prefix="/voice", tags=["voice"])
logger = logging.getLogger(__name__)


@router.websocket("/realtime")
async def realtime(websocket: WebSocket) -> None:
    await websocket.accept()

    detector = TurnDetector()
    session = VoiceSession(httpx.AsyncClient(timeout=settings.request_timeout_seconds))
    turn_task: asyncio.Task | None = None

    async def send(payload: dict) -> None:
        try:
            await websocket.send_json(payload)
        except (WebSocketDisconnect, RuntimeError):
            pass

    async def spawn(coro) -> None:
        nonlocal turn_task
        turn_task = asyncio.create_task(coro)

    await send(
        {
            "type": "ready",
            "sample_rate": detector.sample_rate,
            "frame_ms": detector.frame_ms,
        }
    )

    try:
        while True:
            message = await websocket.receive()

            if message["type"] == "websocket.disconnect":
                break

            audio = message.get("bytes")
            if audio is not None:
                # Drop mic audio mid-answer so Zephyr's own voice can't
                # trigger a second turn through the speakers.
                if session.busy:
                    continue

                turns = detector.feed(audio)

                if not turns and detector.speaking:
                    # Still talking: optionally keep a transcript building.
                    if settings.pretranscribe_enabled:
                        session.start_pretranscribing(detector)
                    draft, covered = "", 0
                else:
                    # The turn just closed, so freeze any draft it built and
                    # let the turn stitch on only the audio that came after.
                    draft, covered = session.stop_pretranscribing()

                for turn in turns:
                    if turn.duration_ms < settings.vad_min_utterance_ms:
                        await send({"type": "ignored", "reason": "too_short", "duration_ms": turn.duration_ms})
                        continue
                    await spawn(session.run_turn(turn, send, draft, covered))
                continue

            text_message = message.get("text")
            if text_message is None:
                continue

            try:
                payload = json.loads(text_message)
            except json.JSONDecodeError:
                await send({"type": "error", "message": "Invalid JSON message."})
                continue

            kind = payload.get("type")

            if kind == "prompt":
                text = (payload.get("text") or "").strip()
                if not text:
                    await send({"type": "error", "message": "Prompt text is empty."})
                elif session.busy:
                    await send({"type": "ignored", "reason": "busy", "transcript": text})
                else:
                    # The UI already rendered the question, so no transcript echo.
                    await spawn(session.answer_text(text, send))
            elif kind == "flush":
                draft, covered = session.stop_pretranscribing()
                turn = detector.flush()
                if turn is not None and turn.duration_ms >= settings.vad_min_utterance_ms and not session.busy:
                    await spawn(session.run_turn(turn, send, draft, covered))
            elif kind == "ping":
                await send({"type": "pong"})

    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Realtime voice socket failed")
    finally:
        if turn_task is not None:
            turn_task.cancel()
        await session.client.aclose()


@router.post("/process")
async def process(file: UploadFile) -> Response:
    """One-shot upload -> transcription -> spoken answer, for testing without a browser."""
    audio = await file.read()

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        transcript = await stt.transcribe(audio, client)
        if not transcript:
            raise HTTPException(status_code=422, detail="Could not detect any speech in that clip.")

        reply = await llm.respond(transcript, llm.Conversation(), client)
        spoken, media_type = await tts.synthesize(reply, client)

    return Response(content=spoken, media_type=media_type)
