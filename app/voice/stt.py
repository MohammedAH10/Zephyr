"""Speech-to-text via Groq's OpenAI-compatible transcription endpoint."""

import httpx

from app.config import settings
from app.voice.errors import check


async def transcribe(wav_bytes: bytes, client: httpx.AsyncClient) -> str:
    response = await client.post(
        f"{settings.groq_base_url}/audio/transcriptions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        files={"file": ("speech.wav", wav_bytes, "audio/wav")},
        data={"model": settings.groq_stt_model, "response_format": "json"},
    )
    check(response, "Speech recognition failed")
    return (response.json().get("text") or "").strip()
