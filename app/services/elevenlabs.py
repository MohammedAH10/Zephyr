import asyncio
import io
import logging
import re
import threading
import wave
from collections.abc import AsyncIterator

from elevenlabs.client import ElevenLabs

from app.core.config import settings

logger = logging.getLogger(__name__)

client = ElevenLabs(api_key=settings.elevenlabs_api_key)

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]")
_CODE_HINT_RE = re.compile(r"[(){}\[\]=<>;:*/\\]|^(?:def|class|import|from|print|const|let|var|function)\b")


def _inline_code(match: re.Match) -> str:
    """Keep short plain-word inline code, turn snippets into speech-friendly text."""
    inner = match.group(1).strip()
    if not inner:
        return " "
    if (
        re.match(r"^(?:def|class|import|from|const|let|var|function)\b", inner)
        or ": " in inner
        or "\n" in inner
    ):
        return " "
    if _CODE_HINT_RE.search(inner):
        return "this"
    return inner


def clean_for_speech(text: str, max_chars: int | None = None) -> str:
    """Turn markdown-ish LLM output into something that sounds natural."""
    if not text:
        return ""

    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"```.*?```", " code example ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"`([^`]*)`", _inline_code, cleaned)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", cleaned)
    cleaned = _URL_RE.sub("", cleaned)
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*\d+[.)]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~>#|]+", "", cleaned)
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if max_chars and len(cleaned) > max_chars:
        cut = cleaned[:max_chars]
        # Prefer ending on a complete sentence instead of mid-clause.
        boundaries = [match.end() for match in re.finditer(r"[.!?](?:\s|$)", cut)]
        if boundaries and boundaries[-1] >= max_chars * 0.5:
            cut = cut[: boundaries[-1]]
        else:
            cut = cut.rsplit(" ", 1)[0].rstrip(" ,.;:") + "."
        cleaned = cut.strip()

    return cleaned


def _pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buf.getvalue()


def _convert(text: str, output_format: str) -> bytes:
    audio = client.text_to_speech.convert(
        text=text,
        voice_id=settings.elevenlabs_voice_id,
        model_id=settings.elevenlabs_model_id,
        output_format=output_format,
        optimize_streaming_latency=settings.elevenlabs_optimize_streaming_latency,
    )
    return b"".join(chunk for chunk in audio if chunk)


async def text_to_speech(text: str) -> tuple[bytes, str]:
    """Non-streaming fallback used when PCM streaming is unavailable."""
    spoken = clean_for_speech(text, settings.tts_max_chars)
    if not spoken:
        return b"", "audio/mpeg"

    output_format = settings.elevenlabs_output_format
    raw = await asyncio.to_thread(_convert, spoken, output_format)

    if output_format.startswith("pcm_"):
        sample_rate = int(output_format.rsplit("_", 1)[-1])
        return _pcm_to_wav(raw, sample_rate), "audio/wav"

    if output_format.startswith("wav_"):
        return raw, "audio/wav"

    return raw, "audio/mpeg"


async def stream_text_to_speech(text: str) -> AsyncIterator[bytes]:
    """Yield raw audio chunks as ElevenLabs generates them.

    The ElevenLabs SDK exposes a synchronous iterator, so it runs in a
    daemon thread and pushes chunks into an asyncio queue. This keeps the
    WebSocket loop free while audio is generated.
    """
    spoken = clean_for_speech(text, settings.tts_max_chars)
    if not spoken:
        return

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes | Exception | None] = asyncio.Queue()
    stopped = threading.Event()

    def put(item: bytes | Exception | None) -> None:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except RuntimeError:
            # The event loop is already gone (client disconnected).
            stopped.set()

    def worker() -> None:
        try:
            chunks = client.text_to_speech.stream(
                voice_id=settings.elevenlabs_voice_id,
                text=spoken,
                model_id=settings.elevenlabs_model_id,
                output_format=settings.elevenlabs_stream_format,
                optimize_streaming_latency=settings.elevenlabs_optimize_streaming_latency,
            )
            for chunk in chunks:
                if stopped.is_set():
                    break
                if chunk:
                    put(chunk)
        except Exception as exc:  # noqa: BLE001 - third-party SDK errors
            put(exc)
        finally:
            put(None)

    thread = threading.Thread(target=worker, name="elevenlabs-tts", daemon=True)
    thread.start()

    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        stopped.set()
