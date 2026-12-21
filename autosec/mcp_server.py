"""autosec MCP tool-server.

GitHub Copilot CLI connects to this over stdio (see .mcp.json) and drives the
whole test autonomously by calling these tools. Every call is audited; scope
and destructive-command guardrails are enforced here, not left to the model.

Tool groups:
  engagement : get_engagement
  browser    : browser_navigate, browser_eval, browser_fill, browser_click,
               browser_login_with_test_account, browser_storage,
               browser_screenshot, browser_close
  kali       : kali_exec
  windows    : win_exec, analyze_binary
  tracking   : record_finding, mark_avenue_exhausted
"""
from __future__ import annotations

import asyncio
import os
from typing import Optional

from mcp.server.fastmcp import FastMCP

from .config import Engagement
from .session import RunStore
from . import guardrails
from .executors.browser import BrowserSession
from .executors.kali import KaliSession
from .executors import windows as win

# --- load engagement + run store ---------------------------------------
_ENG_PATH = os.environ.get("AUTOSEC_ENGAGEMENT")
ENG: Optional[Engagement] = Engagement.load(_ENG_PATH) if _ENG_PATH else None
_ENG_NAME = ENG.engagement if ENG else "adhoc"
STORE = RunStore(_ENG_NAME)

mcp = FastMCP("autosec")
_browser = BrowserSession()
_kali: Optional[KaliSession] = KaliSession(ENG.kali) if ENG else None


def _require_eng() -> Engagement:
    if ENG is None:
        raise RuntimeError(
            "No engagement loaded. Set AUTOSEC_ENGAGEMENT to an engagement YAML "
            "before launching (the run.ps1/run.sh wrappers do this)."
        )
    return ENG


# --- engagement ----------------------------------------------------------
@mcp.tool()
def get_engagement() -> dict:
    """Return the engagement brief: target, scope, and available test-account
    IDs. Contains no passwords. Call this first to learn what you are testing."""
    eng = _require_eng()
    STORE.audit("get_engagement", {})
    return eng.public_summary()


# --- browser -------------------------------------------------------------
@mcp.tool()
async def browser_navigate(url: str) -> dict:
    """Open a URL in the session browser. Refused if the host is out of scope.
    Returns status, title, and any console/network activity observed."""
    eng = _require_eng()
    if not guardrails.host_in_scope(url, eng):
        STORE.audit("browser_navigate.refused", {"url": url})
        return {"refused": True, "reason": f"host of {url!r} is out of scope",
                "allowed_hosts": eng.scope.allowed_hosts}
    res = await _browser.navigate(url)
    STORE.audit("browser_navigate", {"url": url, "status": res.get("status")})
    return res


@mcp.tool()
async def browser_eval(js: str) -> dict:
    """Run a JavaScript snippet in the current page as the body of an async
    function. Use `return <value>` to get a result. This is the primary
    client-side probe: DOM, globals, non-HttpOnly cookies, localStorage, fetch,
    etc. Returns the result plus console messages and network traffic triggered."""
    _require_eng()
    res = await _browser.evaluate(js)
    STORE.audit("browser_eval", {"js": js[:500], "error": res.get("error"),
                                 "net_events": len(res.get("network", []))})
    return res


@mcp.tool()
async def browser_fill(selector: str, value: str) -> dict:
    """Type `value` into the element matching a CSS selector. Do NOT use this for
    passwords — use browser_login_with_test_account so secrets stay server-side."""
    _require_eng()
    res = await _browser.fill(selector, value)
    STORE.audit("browser_fill", {"selector": selector})
    return res


@mcp.tool()
async def browser_click(selector: str) -> dict:
    """Click the element matching a CSS selector."""
    _require_eng()
    res = await _browser.click(selector)
    STORE.audit("browser_click", {"selector": selector})
    return res


@mcp.tool()
async def browser_login_with_test_account(
    account_id: str,
    username_selector: str,
    password_selector: str,
    submit_selector: str,
    login_url: Optional[str] = None,
) -> dict:
    """Log in using a configured test account. The password is read from the
    engagement config server-side and injected into the form; it is never shown
    to you or logged. Give the CSS selectors for the username field, password
    field, and submit button. account_id must be one from get_engagement."""
    eng = _require_eng()
    acct = eng.account(account_id)
    if acct is None:
        return {"error": f"unknown account_id {account_id!r}",
                "available": [a.id for a in eng.test_accounts]}
    if login_url and not guardrails.host_in_scope(login_url, eng):
        return {"refused": True, "reason": f"login_url host out of scope"}
    res = await _browser.login(
        username=acct.username,
        password=acct.resolved_password(),
        username_selector=username_selector,
        password_selector=password_selector,
        submit_selector=submit_selector,
        login_url=login_url,
    )
    STORE.audit("browser_login", {"account_id": account_id, "url": res.get("url")})
    return res


@mcp.tool()
async def browser_storage() -> dict:
    """Dump cookies (values redacted), localStorage, and sessionStorage for the
    current page — useful for spotting tokens/PII stored client-side."""
    _require_eng()
    res = await _browser.storage()
    STORE.audit("browser_storage", {"cookies": len(res.get("cookies", []))})
    return res


@mcp.tool()
async def browser_screenshot(name: str = "screenshot.png", full_page: bool = True) -> dict:
    """Save a screenshot of the current page into the run's evidence folder."""
    _require_eng()
    if not name.endswith((".png", ".jpg", ".jpeg")):
        name += ".png"
    path = STORE.evidence_file(name)
    res = await _browser.screenshot(path, full_page=full_page)
    STORE.audit("browser_screenshot", {"path": str(path)})
    return res


@mcp.tool()
async def browser_close() -> dict:
    """Close the browser (end of the web workflow)."""
    res = await _browser.close()
    STORE.audit("browser_close", {})
    return res


# --- kali ----------------------------------------------------------------
@mcp.tool()
async def kali_exec(command: str, timeout: int = 180) -> dict:
    """Run a shell command on the Kali VM over SSH and return stdout/stderr/exit
    code. Destructive commands are refused. Install tools as needed (e.g.
    `sudo apt-get install -y ffuf`). Keep each call to one logical step so you
    can react to its output."""
    _require_eng()
    if _kali is None:
        return {"error": "no engagement/kali configured"}
    try:
        res = await asyncio.to_thread(_kali.exec, command, timeout)
    except guardrails.GuardrailError as e:
        STORE.audit("kali_exec.refused", {"command": command[:500], "reason": str(e)})
        return {"refused": True, "reason": str(e)}
    except Exception as e:
        res = {"error": f"{type(e).__name__}: {e}"}
    STORE.audit("kali_exec", {"command": command[:500], "exit_code": res.get("exit_code")})
    return res


# --- windows / binaries --------------------------------------------------
@mcp.tool()
async def win_exec(script: str, timeout: int = 180) -> dict:
    """Run a PowerShell command on the Windows host (built-in PowerShell 5.1)
    for static analysis of local binaries. Falls back to /bin/sh off Windows.
    Destructive commands are refused."""
    _require_eng()
    try:
        res = await asyncio.to_thread(win.run_powershell, script, timeout)
    except guardrails.GuardrailError as e:
        STORE.audit("win_exec.refused", {"script": script[:500], "reason": str(e)})
        return {"refused": True, "reason": str(e)}
    except Exception as e:
        res = {"error": f"{type(e).__name__}: {e}"}
    STORE.audit("win_exec", {"script": script[:500], "exit_code": res.get("exit_code")})
    return res


@mcp.tool()
async def analyze_binary(path: str) -> dict:
    """Fast first-pass triage of a local binary with no external tools: size,
    SHA-256/MD5, file-format detection, .NET-managed detection, a sample of
    ASCII strings, and a hint for which disassembler to use next."""
    _require_eng()
    res = await asyncio.to_thread(win.analyze_binary, path)
    STORE.audit("analyze_binary", {"path": path, "format": res.get("format")})
    return res


# --- tracking ------------------------------------------------------------
@mcp.tool()
def record_finding(
    title: str,
    severity: str,
    description: str,
    evidence: str = "",
    recommendation: str = "",
    owasp_ref: str = "",
    affected: str = "",
) -> dict:
    """Record a confirmed security finding. severity is one of
    critical|high|medium|low|info. Record only what you have evidence for;
    include the concrete evidence (request/response, output, snippet)."""
    _require_eng()
    fid = STORE.finding({
        "title": title, "severity": severity.lower(), "description": description,
        "evidence": evidence, "recommendation": recommendation,
        "owasp_ref": owasp_ref, "affected": affected,
    })
    STORE.audit("record_finding", {"id": fid, "title": title, "severity": severity})
    return {"recorded": True, "id": fid}


@mcp.tool()
def mark_avenue_exhausted(avenue: str, notes: str = "") -> dict:
    """Signal that a testing avenue (e.g. 'unauthenticated client-side recon',
    'SQLi on /api/login') has been exhausted, with a short note on what was
    tried. Use this to keep the loop honest about coverage before moving on."""
    _require_eng()
    STORE.audit("avenue_exhausted", {"avenue": avenue, "notes": notes})
    return {"ok": True, "avenue": avenue}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
