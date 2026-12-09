"""Warm the external services once at startup.

Groq's Whisper model and ElevenLabs' first stream request both have a
noticeable cold-start penalty. Warming them while the server is booting
means the user's first spoken turn is as fast as the rest.
"""

import asyncio
import io
import logging
import wave

from app.services.elevenlabs import stream_text_to_speech
from app.services.groq import generate_response, transcribe

logger = logging.getLogger(__name__)


def _silent_wav(duration_ms: int = 250, sample_rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * int(sample_rate * duration_ms / 1000))
    return buffer.getvalue()


async def _warm_stt() -> None:
    try:
        await asyncio.wait_for(
            transcribe(_silent_wav(), "warmup.wav"),
            timeout=20,
        )
        logger.info("Speech-to-text warm")
    except Exception as exc:  # noqa: BLE001 - warmup must never crash startup
        logger.warning("Speech-to-text warmup failed: %s", exc)


async def _warm_llm() -> None:
    try:
        await asyncio.wait_for(
            generate_response(
                [{"role": "user", "content": "Reply with the single word: ready."}],
                max_tokens=24,
            ),
            timeout=20,
        )
        logger.info("Language model warm")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Language model warmup failed: %s", exc)


async def _warm_tts() -> None:
    try:
        async def consume_first_chunk() -> None:
            async for _ in stream_text_to_speech("Ready."):
                break

        await asyncio.wait_for(consume_first_chunk(), timeout=20)
        logger.info("Text-to-speech warm")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Text-to-speech warmup failed: %s", exc)


async def warmup_services() -> None:
    await asyncio.gather(_warm_stt(), _warm_llm(), _warm_tts())
