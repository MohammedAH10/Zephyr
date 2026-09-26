"""Speech-to-text via Groq's OpenAI-compatible transcription endpoint."""

import string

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


def _normalize(word: str) -> str:
    return word.strip(string.punctuation + "“”‘’«»").lower()


def splice_transcript(draft: str, tail: str) -> str:
    """Join a running transcript to a tail transcript that overlaps it.

    The tail window deliberately starts before the draft ended so the last
    words aren't clipped at the split, which means the tail repeats them.
    Drop the longest matching run of words to avoid hearing them twice.
    """
    draft_words = draft.split()
    tail_words = tail.split()
    if not draft_words:
        return tail
    if not tail_words:
        return draft

    for overlap in range(min(len(draft_words), len(tail_words)), 0, -1):
        head = [_normalize(w) for w in draft_words[-overlap:]]
        leading = [_normalize(w) for w in tail_words[:overlap]]
        if head == leading:
            return " ".join(draft_words + tail_words[overlap:])

    return " ".join(draft_words + tail_words)
