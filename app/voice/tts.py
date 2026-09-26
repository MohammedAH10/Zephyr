"""Text-to-speech via the ElevenLabs SDK.

Synthesis can either be collected into one file (used by the one-shot upload
endpoint) or streamed chunk by chunk so the browser can start playing before
the whole reply exists.
"""

from collections.abc import AsyncIterator

from elevenlabs import AsyncElevenLabs

from app.config import settings
from app.voice.audio import pcm16_to_wav
from app.voice.errors import ProviderError

_client: AsyncElevenLabs | None = None


def client() -> AsyncElevenLabs:
    global _client
    if _client is None:
        _client = AsyncElevenLabs(api_key=settings.elevenlabs_api_key)
    return _client


async def stream(text: str) -> AsyncIterator[bytes]:
    """Yield audio chunks as ElevenLabs produces them."""
    try:
        source = client().text_to_speech.stream(
            voice_id=settings.elevenlabs_voice_id,
            text=text,
            model_id=settings.elevenlabs_model_id,
            output_format=settings.elevenlabs_output_format,
        )
        async for chunk in source:
            if chunk:
                yield chunk
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError(f"Voice synthesis failed: {_reason(exc)}") from exc


async def synthesize(text: str) -> tuple[bytes, str]:
    """Return the whole utterance as one decodable file plus its media type."""
    chunks = [chunk async for chunk in stream(text)]
    audio = b"".join(chunks)
    if settings.tts_sample_rate is not None:
        audio = pcm16_to_wav(audio, settings.tts_sample_rate)
    return audio, settings.tts_media_type


def _reason(exc: Exception) -> str:
    """Pull the useful line out of an SDK error, which nests it in a body."""
    for candidate in (str(exc), getattr(exc, "body", None)):
        text = str(candidate or "")
        if "api_key" in text or "authentication" in text:
            return " ".join(text.split())[-200:]
    return " ".join(str(exc).split())[:200]
