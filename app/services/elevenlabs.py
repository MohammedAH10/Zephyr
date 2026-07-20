from elevenlabs.client import ElevenLabs
from app.core.config import settings

client = ElevenLabs(api_key=settings.elevenlabs_api_key)

async def text_to_speech(text: str) -> bytes:
    audio = client.text_to_speech.convert(
        text=text,
        voice_id=settings.elevenlabs_voice_id,
        model_id=settings.elevenlabs_model_id,
        output_format="mp3_44100_128",
    )
    return b"".join(chunk for chunk in audio)