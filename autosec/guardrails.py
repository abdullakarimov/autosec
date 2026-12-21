"""Safety rails for the autonomous agent.

These are not about authorization — the operator runs authorized tests against
their own test environments — but about preventing an autonomous loop from
doing something catastrophic or out-of-scope. Two checks:

1. Scope: web navigation / network actions must target in-scope hosts.
2. Destructive-command blocklist: refuse obviously destructive shell/PowerShell.
"""
from __future__ import annotations

import fnmatch
import re
from urllib.parse import urlparse

from .config import Engagement

# Patterns that are refused outright on Kali/Windows executors.
_DESTRUCTIVE = [
    r"\brm\s+-rf\s+(?:--no-preserve-root\s+)?/(?:\s|$)",
    r"\bmkfs\.",
    r"\bdd\b[^\n]*\bof=/dev/",
    r">\s*/dev/sd[a-z]",
    r":\(\)\s*\{\s*:\|:&\s*\};:",            # fork bomb
    r"\bshutdown\b", r"\breboot\b", r"\bhalt\b", r"\binit\s+0\b",
    r"\bchmod\s+-R\s+0*777\s+/\s*$",
    r"\bRemove-Item\b[^\n]*-Recurse[^\n]*-Force[^\n]*\b[A-Za-z]:\\?\s*$",
    r"\bformat\b\s+[A-Za-z]:",
    r"\bCipher\b[^\n]*/w:",                   # secure-wipe free space
]
_DESTRUCTIVE_RE = [re.compile(p, re.IGNORECASE) for p in _DESTRUCTIVE]


class ScopeError(Exception):
    pass


class GuardrailError(Exception):
    pass


def host_of(url_or_host: str) -> str:
    if "://" in url_or_host:
        return (urlparse(url_or_host).hostname or "").lower()
    return url_or_host.split("/")[0].split(":")[0].lower()


def host_in_scope(url_or_host: str, eng: Engagement) -> bool:
    host = host_of(url_or_host)
    if not host:
        return False
    for bad in eng.scope.out_of_scope:
        if fnmatch.fnmatch(host, bad.lower()):
            return False
    if not eng.scope.allowed_hosts:
        return True  # no scope configured -> permissive (the server warns)
    return any(fnmatch.fnmatch(host, pat.lower()) for pat in eng.scope.allowed_hosts)


def check_command(command: str) -> None:
    """Raise GuardrailError if the command matches a destructive pattern."""
    for rx in _DESTRUCTIVE_RE:
        if rx.search(command):
            raise GuardrailError(
                f"Refused: command matches a destructive-pattern guardrail "
                f"(/{rx.pattern}/). Rephrase to a non-destructive form, or run it "
                f"manually if you are certain."
            )
