"""One spoken turn: audio in, spoken answer out.

The recognizer is run repeatedly against the utterance while the user is still
talking, so by the time they stop there is usually a transcript ready and only
the audio after the last checkpoint has to be recognized. The tail window
overlaps the draft so words spanning the split are not lost.
"""

import asyncio
import base64
import logging
import time
from collections.abc import Awaitable, Callable

import httpx

from app.config import settings
from app.voice import llm, stt, tts
from app.voice.audio import pcm16_to_wav
from app.voice.errors import ProviderError
from app.voice.vad import SpeechTurn, TurnDetector

Send = Callable[[dict], Awaitable[None]]

logger = logging.getLogger(__name__)


class VoiceSession:
    """Per-connection state: conversation history, HTTP pool, and the
    in-progress transcript of whatever the user is saying right now."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.conversation = llm.Conversation()
        self.busy = False
        self._draft = ""
        self._draft_bytes = 0
        self._pretranscribe: asyncio.Task | None = None

    def start_pretranscribing(self, detector: TurnDetector) -> None:
        if self._pretranscribe is None:
            self._pretranscribe = asyncio.create_task(self._pretranscribe_loop(detector))

    def stop_pretranscribing(self) -> tuple[str, int]:
        """Freeze the in-progress transcript and hand it to the caller.

        Synchronous on purpose: the caller needs the draft before it spawns
        the turn, otherwise a still-running pre-transcription could overwrite
        it or a new utterance could start bleeding into it.
        """
        task, self._pretranscribe = self._pretranscribe, None
        if task is not None:
            task.cancel()
        draft, covered = self._draft, self._draft_bytes
        self._draft, self._draft_bytes = "", 0
        return draft, covered

    async def _pretranscribe_loop(self, detector: TurnDetector) -> None:
        """Re-transcribe the utterance as it grows, one call at a time.

        Sequential on purpose: a snapshot's result is only useful if it lands
        while the user is still talking, and recognition of a growing clip
        takes about as long as the gap we would otherwise be sleeping. Pacing
        off the calls themselves keeps the draft as fresh as the recognizer
        can manage, which is what makes the closing tail cheap.
        """
        gap = settings.pretranscribe_interval_ms / 1000
        floor_bytes = self._bytes_for_ms(settings.pretranscribe_min_audio_ms)

        while True:
            if not detector.speaking:
                return

            audio = detector.snapshot()
            if len(audio) < floor_bytes:
                await asyncio.sleep(gap)
                continue

            try:
                text = await stt.transcribe(pcm16_to_wav(audio, settings.audio_sample_rate), self.client)
            except ProviderError as exc:
                logger.debug("Pre-transcription skipped: %s", exc)
            else:
                # The utterance may have closed while we waited on the API.
                if text and detector.speaking:
                    self._draft = text
                    self._draft_bytes = len(audio)

            await asyncio.sleep(gap)

    @staticmethod
    def _bytes_for_ms(milliseconds: int) -> int:
        return settings.audio_sample_rate * milliseconds // 1000 * 2

    async def _transcribe_turn(self, turn: SpeechTurn, draft: str, covered: int) -> str:
        if not draft or not covered:
            return await stt.transcribe(pcm16_to_wav(turn.pcm, settings.audio_sample_rate), self.client)

        overlap = self._bytes_for_ms(settings.pretranscribe_overlap_ms)
        tail = turn.pcm[max(0, covered - overlap) :]
        if not tail:
            return draft

        tail_text = await stt.transcribe(pcm16_to_wav(tail, settings.audio_sample_rate), self.client)
        return stt.splice_transcript(draft, tail_text) or draft

    async def run_turn(self, turn: SpeechTurn, send: Send, draft: str = "", covered: int = 0) -> None:
        self.busy = True
        try:
            await send({"type": "speech_ended", "duration_ms": turn.duration_ms, "reason": turn.reason})

            transcript = (await self._transcribe_turn(turn, draft, covered)).strip()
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

        sample_rate = settings.tts_sample_rate
        if sample_rate is None:
            # Not a raw-PCM format, so the chunks are only playable once the
            # whole thing is assembled. Fall back to one complete message.
            audio, media_type = await tts.synthesize(reply)
            await send(
                {
                    "type": "response_audio",
                    "media_type": media_type,
                    "audio_base64": base64.b64encode(audio).decode("ascii"),
                }
            )
            return

        index = 0
        pending = bytearray()
        last_flush = time.monotonic()
        async for chunk in tts.stream(reply):
            pending.extend(chunk)
            # ElevenLabs emits very small chunks. Sending each one would mean
            # thousands of WebSocket messages per reply, so batch them until
            # there is enough audio to be worth a message.
            elapsed_ms = (time.monotonic() - last_flush) * 1000
            if len(pending) >= settings.tts_delta_bytes or elapsed_ms >= settings.tts_delta_max_ms:
                await send(
                    {
                        "type": "response_audio_delta",
                        "index": index,
                        "sample_rate": sample_rate,
                        "audio_base64": base64.b64encode(bytes(pending)).decode("ascii"),
                    }
                )
                index += 1
                pending.clear()
                last_flush = time.monotonic()

        if pending:
            await send(
                {
                    "type": "response_audio_delta",
                    "index": index,
                    "sample_rate": sample_rate,
                    "audio_base64": base64.b64encode(bytes(pending)).decode("ascii"),
                }
            )
            index += 1
        await send({"type": "response_audio_end", "chunks": index})
