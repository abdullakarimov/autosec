"""autosec CLI — the thin, guardrailed tool surface the Copilot agent calls.

In the re-based design the *browser* work is done by VS Code's built-in browser
tools (no MCP, no Playwright install). Python's job shrinks to the pieces that
benefit from code-level guardrails, clean capture, and a structured deliverable:

    python -m autosec engagement      --engagement <name>
    python -m autosec scope-check     --engagement <name> --url <url>
    python -m autosec run-start       --engagement <name>
    python -m autosec audit           --engagement <name> --kind browser_eval --summary "..."
    python -m autosec record-finding  --engagement <name> --title "..." --severity high ...
    python -m autosec kali-exec       --engagement <name> --command "nmap -sV ..."
    python -m autosec win-exec        --engagement <name> --script "Get-ChildItem ..."
    python -m autosec analyze-binary  --engagement <name> --path "C:\\build\\app.exe"
    python -m autosec report          --engagement <name> [--run <dir>] [-o report.md]

Every command prints a single JSON object to stdout, so the agent can parse the
result and decide the next step. Engagement resolution: --engagement accepts a
name under engagements/ or a path to a YAML; falls back to $AUTOSEC_ENGAGEMENT.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .config import Engagement
from .session import RunStore
from . import guardrails
from .executors import windows as win
from .reporting.report import build_markdown


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, default=str, indent=2) + "\n")


def _fail(msg: str, code: int = 2):
    _emit({"ok": False, "error": msg})
    raise SystemExit(code)


def _load_engagement(args) -> Engagement:
    ref = getattr(args, "engagement", None) or os.environ.get("AUTOSEC_ENGAGEMENT")
    if not ref:
        _fail("no engagement: pass --engagement <name|path> or set AUTOSEC_ENGAGEMENT")
    p = Path(ref)
    if not p.exists():
        cand = Path("engagements") / ref / "engagement.yaml"
        if not cand.exists():
            cand = Path("engagements") / f"{ref}.yaml"
        p = cand
    if not p.exists():
        _fail(f"engagement config not found: {ref!r}")
    return Engagement.load(p)


# --- command handlers ----------------------------------------------------
def cmd_engagement(args) -> None:
    eng = _load_engagement(args)
    _emit({"ok": True, **eng.public_summary()})


def cmd_scope_check(args) -> None:
    eng = _load_engagement(args)
    in_scope = guardrails.host_in_scope(args.url, eng)
    _emit({"ok": True, "url": args.url, "host": guardrails.host_of(args.url),
           "in_scope": in_scope, "allowed_hosts": eng.scope.allowed_hosts,
           "out_of_scope": eng.scope.out_of_scope})


def cmd_run_start(args) -> None:
    eng = _load_engagement(args)
    store = RunStore.start_new(eng.engagement)
    store.audit("run_start", {"engagement": eng.engagement})
    _emit({"ok": True, "run_dir": str(store.dir)})


def cmd_audit(args) -> None:
    eng = _load_engagement(args)
    store = RunStore.resolve(eng.engagement)
    step = store.audit(args.kind, {"summary": args.summary})
    _emit({"ok": True, "step": step, "run_dir": str(store.dir)})


def cmd_record_finding(args) -> None:
    eng = _load_engagement(args)
    store = RunStore.resolve(eng.engagement)
    fid = store.finding({
        "title": args.title,
        "severity": args.severity.lower(),
        "description": args.description,
        "evidence": args.evidence,
        "recommendation": args.recommendation,
        "owasp_ref": args.owasp_ref,
        "affected": args.affected,
    })
    store.audit("record_finding", {"id": fid, "title": args.title, "severity": args.severity})
    _emit({"ok": True, "id": fid, "run_dir": str(store.dir)})


def cmd_kali_exec(args) -> None:
    eng = _load_engagement(args)
    if not eng.kali.host:
        _fail("no kali.host configured in the engagement YAML")
    from .executors.kali import KaliSession  # imported here so paramiko is optional elsewhere
    store = RunStore.resolve(eng.engagement)
    try:
        res = KaliSession(eng.kali).exec(args.command, timeout=args.timeout)
    except guardrails.GuardrailError as e:
        store.audit("kali_exec.refused", {"command": args.command[:500], "reason": str(e)})
        _emit({"ok": False, "refused": True, "reason": str(e)})
        return
    except Exception as e:
        store.audit("kali_exec.error", {"command": args.command[:500], "error": str(e)})
        _emit({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return
    store.audit("kali_exec", {"command": args.command[:500], "exit_code": res.get("exit_code")})
    _emit({"ok": True, **res})


def cmd_win_exec(args) -> None:
    eng = _load_engagement(args)
    store = RunStore.resolve(eng.engagement)
    try:
        res = win.run_powershell(args.script, timeout=args.timeout)
    except guardrails.GuardrailError as e:
        store.audit("win_exec.refused", {"script": args.script[:500], "reason": str(e)})
        _emit({"ok": False, "refused": True, "reason": str(e)})
        return
    store.audit("win_exec", {"script": args.script[:500], "exit_code": res.get("exit_code")})
    _emit({"ok": True, **res})


def cmd_analyze_binary(args) -> None:
    eng = _load_engagement(args)
    store = RunStore.resolve(eng.engagement)
    res = win.analyze_binary(args.path)
    store.audit("analyze_binary", {"path": args.path, "format": res.get("format")})
    _emit({"ok": True, **res})


def cmd_report(args) -> None:
    eng = _load_engagement(args)
    run_dir = Path(args.run) if args.run else RunStore.current_dir(eng.engagement)
    if not run_dir or not run_dir.exists():
        _fail("no run to report on (pass --run <dir> or start one with run-start)")
    md = build_markdown(run_dir)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        _emit({"ok": True, "run_dir": str(run_dir), "written": args.output})
    else:
        sys.stdout.write(md)


# --- parser --------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="autosec", description="Autonomous appsec agent CLI.")
    sub = ap.add_subparsers(dest="command", required=True)

    def add_eng(p):
        p.add_argument("--engagement", "-e", help="engagement name under engagements/, or a path to a YAML")

    p = sub.add_parser("engagement", help="print the engagement brief (no secrets)")
    add_eng(p); p.set_defaults(func=cmd_engagement)

    p = sub.add_parser("scope-check", help="check whether a URL/host is in scope")
    add_eng(p); p.add_argument("--url", required=True); p.set_defaults(func=cmd_scope_check)

    p = sub.add_parser("run-start", help="start a fresh run (new audit log + findings)")
    add_eng(p); p.set_defaults(func=cmd_run_start)

    p = sub.add_parser("audit", help="append an audit record (e.g. log a browser step)")
    add_eng(p); p.add_argument("--kind", required=True); p.add_argument("--summary", default="")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("record-finding", help="record a confirmed finding")
    add_eng(p)
    p.add_argument("--title", required=True)
    p.add_argument("--severity", required=True, choices=["critical", "high", "medium", "low", "info"])
    p.add_argument("--description", required=True)
    p.add_argument("--evidence", default="")
    p.add_argument("--recommendation", default="")
    p.add_argument("--owasp-ref", dest="owasp_ref", default="")
    p.add_argument("--affected", default="")
    p.set_defaults(func=cmd_record_finding)

    p = sub.add_parser("kali-exec", help="run a (guardrailed) command on the Kali VM over SSH")
    add_eng(p); p.add_argument("--command", required=True); p.add_argument("--timeout", type=int, default=180)
    p.set_defaults(func=cmd_kali_exec)

    p = sub.add_parser("win-exec", help="run a (guardrailed) PowerShell command locally")
    add_eng(p); p.add_argument("--script", required=True); p.add_argument("--timeout", type=int, default=180)
    p.set_defaults(func=cmd_win_exec)

    p = sub.add_parser("analyze-binary", help="fast static triage of a local binary")
    add_eng(p); p.add_argument("--path", required=True); p.set_defaults(func=cmd_analyze_binary)

    p = sub.add_parser("report", help="render the run's findings to Markdown")
    add_eng(p); p.add_argument("--run", help="run dir (default: current run)")
    p.add_argument("-o", "--output"); p.set_defaults(func=cmd_report)

    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
