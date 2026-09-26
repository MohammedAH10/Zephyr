"""Chat completions via Groq."""

from collections import deque

import httpx

from app.config import settings
from app.voice.errors import ProviderError, check

SYSTEM_PROMPT = (
    "You are Zephyr, a voice assistant. Everything you say is read out loud, "
    "so answer in short, natural spoken sentences, usually under four sentences. "
    "No markdown, no bullet points, no URLs, no code blocks, and no emoji. Be warm "
    "and direct. If you don't know something, say so plainly instead of guessing."
)


class Conversation:
    """Rolling in-memory history so follow-up questions have context."""

    def __init__(self, max_turns: int = settings.history_turns) -> None:
        self._turns: deque[tuple[str, str]] = deque(maxlen=max_turns)

    def messages(self, user_text: str) -> list[dict[str, str]]:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for question, answer in self._turns:
            messages.append({"role": "user", "content": question})
            messages.append({"role": "assistant", "content": answer})
        messages.append({"role": "user", "content": user_text})
        return messages

    def remember(self, question: str, answer: str) -> None:
        self._turns.append((question, answer))


async def respond(user_text: str, conversation: Conversation, client: httpx.AsyncClient) -> str:
    response = await client.post(
        f"{settings.groq_base_url}/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        json={
            "model": settings.groq_llm_model,
            "messages": conversation.messages(user_text),
            "temperature": settings.llm_temperature,
            "max_tokens": settings.llm_max_tokens,
        },
    )
    check(response, "The model request failed")

    content = (response.json()["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise ProviderError("The model returned an empty response.")

    conversation.remember(user_text, content)
    return content
