"""Shared error type for outbound provider calls."""

import httpx


class ProviderError(RuntimeError):
    """A provider call failed; the message is safe to surface in the UI."""


def check(response: httpx.Response, what: str) -> None:
    """Raise a ProviderError carrying the provider's own explanation."""
    if response.status_code < 400:
        return

    detail = ""
    try:
        body = response.json()
        detail = (body.get("detail") or {}).get("message") or body.get("error", {}).get("message") or ""
        if isinstance(detail, dict):
            detail = detail.get("message", "")
    except (ValueError, AttributeError):
        detail = response.text

    detail = " ".join(str(detail).split())[:200]
    raise ProviderError(f"{what} ({response.status_code})" + (f": {detail}" if detail else "."))
