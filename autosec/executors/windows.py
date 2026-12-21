"""Windows / binary static-analysis executor.

Runs on the Windows host (the orchestrator machine). ``run_powershell`` executes
PowerShell on Windows and falls back to /bin/sh elsewhere so the scaffold stays
testable during development on macOS/Linux. ``analyze_binary`` is a fast, pure-
Python first pass (hashes, format detection, .NET detection, strings) that needs
no external tools, so the agent can triage a build before reaching for ilspy /
ghidra / jadx on Kali.
"""
from __future__ import annotations

import hashlib
import platform
import subprocess
from pathlib import Path

from ..guardrails import check_command
from .. import util

_IS_WINDOWS = platform.system() == "Windows"


def run_powershell(script: str, timeout: int = 180, cwd: str | None = None) -> dict:
    check_command(script)
    if _IS_WINDOWS:
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
        shell = "powershell-5.1"
    else:
        cmd = ["/bin/sh", "-c", script]
        shell = "sh (dev fallback, not Windows)"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "error": f"timeout after {timeout}s", "shell": shell}
    return {
        "exit_code": p.returncode,
        "stdout": util.truncate(p.stdout, 24000),
        "stderr": util.truncate(p.stderr, 8000),
        "shell": shell,
    }


def _ascii_strings(data: bytes, minlen: int = 6, limit: int = 150) -> list[str]:
    out: list[str] = []
    cur = bytearray()
    for b in data:
        if 32 <= b < 127:
            cur.append(b)
        else:
            if len(cur) >= minlen:
                out.append(cur.decode("ascii", "replace"))
                if len(out) >= limit:
                    break
            cur = bytearray()
    return out


def analyze_binary(path: str) -> dict:
    p = Path(path).expanduser()
    if not p.exists():
        return {"error": f"not found: {p}"}
    if p.is_dir():
        return {"error": f"is a directory (point at a file): {p}"}

    data = p.read_bytes()
    info: dict = {
        "path": str(p),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
    }
    head = data[:8]
    if head[:2] == b"MZ":
        fmt = "PE/DOS (Windows .exe/.dll)"
    elif head[:4] == b"\x7fELF":
        fmt = "ELF (Linux executable)"
    elif head[:4] == b"PK\x03\x04":
        fmt = "ZIP container (jar/apk/nupkg/office/archive)"
    elif head[:4] == b"\xca\xfe\xba\xbe":
        fmt = "Java .class or Mach-O fat binary"
    elif head[:4] in (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf"):
        fmt = "Mach-O (macOS executable)"
    else:
        fmt = "unknown"
    info["format"] = fmt
    # .NET CLR metadata signature ("BSJB") indicates a managed assembly (ilspy/dnSpy target).
    info["dotnet_managed"] = b"BSJB" in data
    info["ascii_strings_sample"] = _ascii_strings(data)
    info["hint"] = _tool_hint(fmt, info["dotnet_managed"])
    return info


def _tool_hint(fmt: str, dotnet: bool) -> str:
    if dotnet or "PE/DOS" in fmt and dotnet:
        return "Managed .NET assembly -> decompile with ilspycmd / dnSpy."
    if "PE/DOS" in fmt:
        return "Native PE -> Ghidra / radare2 / strings; check signing & imports."
    if "ZIP container" in fmt:
        return "Unzip; if APK -> jadx / apktool; if jar -> jadx / cfr."
    if "ELF" in fmt:
        return "Ghidra / radare2 / checksec."
    return "Inspect with 'file', strings, and a hex viewer to determine toolchain."
