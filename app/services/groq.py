from groq import AsyncGroq

from app.core.config import settings

client = AsyncGroq(api_key=settings.groq_api_key)

async def transcribe(audio_bytes: bytes, filename: str = "audio.wav") -> str:
    transcription = await client.audio.transcriptions.create(
        file=(filename, audio_bytes),
        model=settings.groq_stt_model,
        response_format="text",
    )
    return transcription

async def generate_response(messages: list[dict]) -> str:
    completion = await client.chat.completions.create(
        model=settings.groq_llm_model,
        messages=messages,
        temperature=0.7,
        max_tokens=1024,
    )
    return completion.choices[0].messages.content or ""