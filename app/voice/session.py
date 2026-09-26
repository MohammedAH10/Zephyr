"""One spoken turn: audio in, spoken answer out."""

import base64
import logging
from collections.abc import Awaitable, Callable

import httpx

from app.config import settings
from app.voice import llm, stt, tts
from app.voice.audio import pcm16_to_wav
from app.voice.errors import ProviderError
from app.voice.vad import SpeechTurn

Send = Callable[[dict], Awaitable[None]]

logger = logging.getLogger(__name__)


class VoiceSession:
    """Per-connection state: conversation history plus a shared HTTP pool."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.conversation = llm.Conversation()
        self.busy = False

    async def run_turn(self, turn: SpeechTurn, send: Send) -> None:
        self.busy = True
        try:
            await send({"type": "speech_ended", "duration_ms": turn.duration_ms, "reason": turn.reason})

            transcript = await stt.transcribe(pcm16_to_wav(turn.pcm, settings.audio_sample_rate), self.client)
            if not transcript:
                await send({"type": "ignored", "reason": "empty_transcript"})
                return

            await send({"type": "transcript", "text": transcript, "accepted": True, "reason": "accepted"})
            await self._answer(transcript, send)
        except ProviderError as exc:
            logger.warning("Turn failed: %s", exc)
            await send({"type": "error", "message": str(exc)})
        except Exception:
            logger.exception("Unexpected failure during voice turn")
            await send({"type": "error", "message": "Something went wrong handling that."})
        finally:
            self.busy = False

    async def answer_text(self, text: str, send: Send) -> None:
        """Handle a typed prompt, skipping speech recognition."""
        self.busy = True
        try:
            await self._answer(text, send)
        except ProviderError as exc:
            await send({"type": "error", "message": str(exc)})
        except Exception:
            logger.exception("Unexpected failure during text turn")
            await send({"type": "error", "message": "Something went wrong handling that."})
        finally:
            self.busy = False

    async def _answer(self, question: str, send: Send) -> None:
        reply = await llm.respond(question, self.conversation, self.client)
        await send({"type": "response_text", "text": reply})

        audio, media_type = await tts.synthesize(reply, self.client)
        await send(
            {
                "type": "response_audio",
                "media_type": media_type,
                "audio_base64": base64.b64encode(audio).decode("ascii"),
            }
        )
