import asyncio
import logging
import re
from typing import Any

from groq import (
    APIConnectionError,
    APIStatusError,
    AsyncGroq,
    RateLimitError,
)

from app.core.config import settings

logger = logging.getLogger(__name__)

client = AsyncGroq(api_key=settings.groq_api_key, max_retries=0)

# Whisper hallucinates these on silence, room noise, and short blips.
# They must never reach the agent: that is what makes Zephyr answer
# confidently about something the user never said.
_HALLUCINATIONS = {
    "thank you",
    "thank you.",
    "thanks",
    "thanks.",
    "thank you very much",
    "thanks for watching",
    "thank you for watching",
    "thanks for watching!",
    "please subscribe",
    "subscribe",
    "like and subscribe",
    "see you next time",
    "see you",
    "bye",
    "bye.",
    "goodbye",
    "goodbye.",
    "you",
    "the end",
    "music",
    "[music]",
    "(silence)",
    "silence",
    "applause",
    "[applause]",
    "subtitles by",
    "amara.org",
    "www.amara.org",
}

_PUNCT_ONLY = re.compile(r"^[\W_]+$", re.UNICODE)
_WORD = re.compile(r"[a-zA-Z0-9]", re.UNICODE)


def clean_transcript(text: str) -> str:
    """Normalise Whisper output and drop known hallucinations."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return ""

    # Remove leading/trailing quote artefacts and stray spaces.
    cleaned = cleaned.strip("\"'` ")

    if not cleaned or _PUNCT_ONLY.match(cleaned) or not _WORD.search(cleaned):
        return ""

    lowered = cleaned.lower().strip(" .,!?:;\"'")
    if lowered in _HALLUCINATIONS:
        logger.debug("Dropped Whisper hallucination: %r", cleaned)
        return ""

    # A single word repeated many times is almost always a decode loop.
    words = lowered.split()
    if len(words) >= 4 and len(set(words)) == 1:
        logger.debug("Dropped repeated Whisper output: %r", cleaned)
        return ""

    return cleaned


def _retry_delay(exc: Exception, attempt: int) -> float:
    if isinstance(exc, RateLimitError):
        return 0.75 * (attempt + 1)
    if isinstance(exc, APIStatusError) and exc.status_code in (429, 500, 502, 503, 504):
        return 0.4 * (attempt + 1)
    return 0.25 * (attempt + 1)


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, (RateLimitError, APIConnectionError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code in (429, 500, 502, 503, 504)
    return False


async def transcribe(audio_bytes: bytes, filename: str = "audio.wav") -> str:
    """Transcribe a short WAV clip with Whisper on Groq.

    - `language` prevents language auto-detection from guessing wrong on
      short/noisy clips.
    - `temperature=0` makes decoding deterministic and stops the model from
      wandering into hallucinated sentences.
    - `prompt` biases proper nouns (Zephyr, arXiv, RAG, ...).
    """
    if not audio_bytes or len(audio_bytes) < 1000:
        return ""

    kwargs: dict[str, Any] = {
        "file": (filename, audio_bytes),
        "model": settings.groq_stt_model,
        "response_format": "json",
        "temperature": 0.0,
        "timeout": settings.groq_stt_timeout_seconds,
    }
    if settings.groq_stt_language:
        kwargs["language"] = settings.groq_stt_language
    if settings.groq_stt_prompt:
        kwargs["prompt"] = settings.groq_stt_prompt

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            result = await client.audio.transcriptions.create(**kwargs)
            text = getattr(result, "text", result)
            return clean_transcript(str(text))
        except Exception as exc:  # noqa: BLE001 - third-party SDK errors
            last_error = exc
            if attempt == 0 and _retryable(exc):
                await asyncio.sleep(_retry_delay(exc, attempt))
                continue
            break

    logger.warning("Transcription failed: %s", last_error)
    return ""


async def generate_response(
    message: list[dict],
    max_tokens: int | None = None,
    temperature: float | None = None,
    model: str | None = None,
    reasoning_effort: str | None = None,
) -> str:
    """Fast chat completion tuned for spoken replies."""
    chosen_model = model or settings.groq_llm_model
    chosen_tokens = max_tokens or settings.llm_max_tokens

    kwargs: dict[str, Any] = {
        "model": chosen_model,
        "messages": message,
        "temperature": settings.llm_temperature if temperature is None else temperature,
        "max_tokens": chosen_tokens,
        "timeout": settings.groq_llm_timeout_seconds,
    }

    effort = reasoning_effort or settings.groq_reasoning_effort
    # gpt-oss models spend tokens on hidden reasoning; "low" keeps voice
    # replies snappy. Other models reject the parameter.
    if effort and "gpt-oss" in chosen_model:
        kwargs["reasoning_effort"] = effort
        kwargs["reasoning_format"] = "hidden"

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            completion = await client.chat.completions.create(**kwargs)
            content = (completion.choices[0].message.content or "").strip()
            if content:
                return content

            # The model can burn the whole budget on reasoning and return
            # no visible content. Retry once with more room.
            if attempt == 0:
                kwargs["max_tokens"] = max(chosen_tokens * 2, 400)
                continue
            logger.warning("Groq returned an empty completion")
            return "I'm sorry, I didn't catch that. Could you say it again?"
        except Exception as exc:  # noqa: BLE001 - third-party SDK errors
            last_error = exc
            if attempt == 0 and _retryable(exc):
                await asyncio.sleep(_retry_delay(exc, attempt))
                continue
            break

    logger.warning("Chat completion failed: %s", last_error)
    return "I'm having trouble reaching my language model right now. Please try again."
