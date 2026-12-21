# autosec

Autonomous application security testing agent that automates the iterative
pentest loop — propose a probe, run it, read the output, iterate until each
avenue is exhausted — for web apps (unauthenticated **and** authenticated) and
desktop binaries.

## Architecture (Copilot-only, zero extra install on Windows beyond Python)

Your org approves **Copilot only**, third-party **MCP is disabled** by org policy,
and installing software is a hassle. So autosec is built around what you already
have:

- **Brain + browser: VS Code Copilot agent mode.** Its **built-in browser tools**
  (GA July 2026) drive a real browser — `navigate`, `readPage`, console,
  screenshots, and **`runPlaywrightCode`** for deep probes (run JS in the page,
  read storage, capture network). These are **built into VS Code — no MCP, no
  Playwright install** — so they route around the MCP policy block.
- **Executors + bookkeeping: a thin `autosec` Python CLI** the agent runs in the
  integrated terminal. It handles the things that benefit from code-level
  **guardrails** (scope + destructive-command refusal), **secret redaction**, a
  structured **audit log**, **findings**, and the **report**. Light dependencies,
  Python 3.14-friendly.

```
                 VS Code — Copilot agent mode
   ┌─────────────────────────────┬───────────────────────────────┐
   │  built-in BROWSER tools      │   integrated TERMINAL          │
   │  navigate / readPage /       │   python -m autosec <cmd> ...  │
   │  console / screenshot /      │   ├─ scope-check / audit        │
   │  runPlaywrightCode (JS,      │   ├─ kali-exec  (SSH, guarded)  │
   │  storage, network)           │   ├─ win-exec   (PowerShell)    │
   │        ▼ web app             │   ├─ analyze-binary             │
   │   test target                │   └─ record-finding / report    │
   └─────────────────────────────┴───────────────────────────────┘
                                   writes → engagements/<name>/runs/<ts>/
```

> **Tradeoff vs. a Python-driven browser:** when the agent uses the built-in
> browser, autosec's code-level guardrails don't wrap the browser — scope/secret
> enforcement there is instruction-level + VS Code's tab approval. Use the
> optional MCP/Playwright path (below) if you need code-enforced browser rails.

## Requirements

- **VS Code + GitHub Copilot** (agent mode), with browser tools enabled
  (`workbench.browser.enableChatTools`). No MCP required.
- **Python 3.14** (3.10+). Per-user install from python.org avoids admin rights.
- For the Kali workflow: SSH reachability from your machine to the Kali VM.

## Install

```bash
pip install -e .          # core only: paramiko, PyYAML, pydantic
```

No Playwright or MCP package needed for the primary workflow.

## Configure an engagement

```bash
mkdir -p engagements/myapp
cp engagements/example.yaml engagements/myapp/engagement.yaml
# edit base_url, scope.allowed_hosts, test_accounts, kali.*
```

## Run (in VS Code agent mode — primary)

1. Open this repo in VS Code; make sure Copilot **agent mode** and **browser
   tools** are on. `.github/copilot-instructions.md` gives the agent its standing
   rules automatically.
2. In agent mode, point it at a mission prompt (attach/paste the relevant file):
   - `autosec/prompts/web_recon.md` — browser-console recon loop (unauth + auth)
   - `autosec/prompts/kali_recon.md` — terminal recon/scan loop
   - `autosec/prompts/desktop_static.md` — binary static analysis
   Tell it the engagement name. It will run `python -m autosec ...` in the
   terminal and drive the browser itself.

## The `autosec` CLI (what the agent calls)

```bash
python -m autosec engagement      -e myapp                 # brief (no secrets)
python -m autosec run-start        -e myapp                 # begin a run
python -m autosec scope-check      -e myapp --url https://… # in scope?
python -m autosec audit            -e myapp --kind browser_eval --summary "…"
python -m autosec record-finding   -e myapp --title "…" --severity high --description "…" --evidence "…"
python -m autosec kali-exec        -e myapp --command "nmap -sV …"
python -m autosec win-exec         -e myapp --script "Get-ChildItem …"
python -m autosec analyze-binary   -e myapp --path "C:\\build\\app.exe"
python -m autosec report           -e myapp -o report.md
```

Each prints one JSON object. Every run writes `engagements/<name>/runs/<ts>/`
with `audit.log`, `findings.jsonl`, and `evidence/` (all git-ignored).

## Optional fallbacks (kept in the repo)

- **MCP server** (`autosec/mcp_server.py`, `.mcp.json`): if your org ever enables
  MCP, `pip install "mcp>=1.2.0"` and drive the same executors as typed MCP tools.
- **Python browser** (`autosec/executors/browser.py`): `pip install "playwright>=1.49"`
  for a code-guardrailed browser (point it at system Edge via `channel="msedge"`
  to avoid a Chromium download). Useful when a target is only reachable where VS
  Code's browser can't go, or when you need code-enforced browser rails.
- **Copilot CLI launchers** (`launch/run.ps1`, `run.sh`): terminal-only
  (kali/desktop) runs via the Copilot CLI. The CLI has no built-in browser, so
  web stays in VS Code agent mode.

## Safety model

Authorized testing of your own test environments, with rails on the autonomous
loop: **scope** enforcement (`scope-check`, and host checks in the executors),
**destructive-command refusal** (Kali/Windows), **secret hygiene** (auth headers
/ cookies redacted; passwords never printed), and a **full audit log**. Adjust
scope per engagement and patterns in `autosec/guardrails.py`.
