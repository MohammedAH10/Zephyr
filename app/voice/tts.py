"""Text-to-speech via ElevenLabs."""

import httpx

from app.config import settings
from app.voice.audio import pcm16_to_wav
from app.voice.errors import check


async def synthesize(text: str, client: httpx.AsyncClient) -> tuple[bytes, str]:
    """Return encoded audio and the media type the browser should decode it as."""
    response = await client.post(
        f"{settings.elevenlabs_base_url}/text-to-speech/{settings.elevenlabs_voice_id}",
        headers={"xi-api-key": settings.elevenlabs_api_key},
        params={"output_format": settings.elevenlabs_output_format},
        json={"text": text, "model_id": settings.elevenlabs_model_id},
    )
    check(response, "Voice synthesis failed")

    audio = response.content
    if settings.tts_sample_rate is not None:
        audio = pcm16_to_wav(audio, settings.tts_sample_rate)
    return audio, settings.tts_media_type
