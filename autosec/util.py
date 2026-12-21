"""Small shared helpers: redaction and truncation."""
from __future__ import annotations

from typing import Mapping

# Header names whose values must never be surfaced to the model or logs verbatim.
_SENSITIVE_HEADERS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-auth-token",
    "x-csrf-token",
    "x-xsrf-token",
    "api-key",
}


def truncate(text: str, limit: int) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated {len(text) - limit} chars]"


def redact_headers(headers: Mapping[str, str] | None) -> dict:
    """Return headers with sensitive values masked.

    We keep the *presence* of auth material (useful signal for a pentest) but
    never leak the actual token/cookie value into the model's context or logs.
    """
    if not headers:
        return {}
    out: dict[str, str] = {}
    for k, v in headers.items():
        if k.lower() in _SENSITIVE_HEADERS:
            out[k] = f"<redacted: {len(v)} chars>"
        else:
            out[k] = v
    return out
