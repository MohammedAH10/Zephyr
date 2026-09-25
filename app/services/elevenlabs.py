import asyncio
import io
import wave

from elevenlabs.client import ElevenLabs

from app.core.config import settings

client = ElevenLabs(api_key=settings.elevenlabs_api_key)


def _pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buf.getvalue()


async def text_to_speech(text: str) -> tuple[bytes, str]:
    output_format = settings.elevenlabs_output_format
    def synthesize() -> bytes:
        audio = client.text_to_speech.convert(
            text=text,
            voice_id=settings.elevenlabs_voice_id,
            model_id=settings.elevenlabs_model_id,
            output_format=output_format,
        )
        return b"".join(chunk for chunk in audio)

    raw = await asyncio.to_thread(synthesize)

    if output_format.startswith("pcm_"):
        sample_rate = int(output_format.split("_")[1])
        return _pcm_to_wav(raw, sample_rate), "audio/wav"

    return raw, "audio/mpeg"
