# autosec

Autonomous application security testing agent — **driven by GitHub Copilot CLI**.

It automates the iterative pentest loop you otherwise run by hand: an LLM
proposes a probe (browser-console JS, a Kali terminal command, or a binary
static-analysis step), a safe executor runs it against the target, the output is
captured and fed back, and the loop repeats until each avenue is exhausted — for
web apps (unauthenticated **and** authenticated) and desktop binaries.

## Why this design

Your org approves **Copilot only**. GitHub Copilot CLI is the one officially
supported, Copilot-entitled way to drive an autonomous loop programmatically
(`-p` non-interactive mode, `--output-format json`, scoped `--allow-tool`,
`--share` audit transcript, and **MCP** support). So:

- **Copilot CLI is the brain / loop driver** — it runs the probe→observe→iterate
  loop autonomously.
- **autosec is an MCP tool-server** — it gives Copilot a set of *safe, scope-
  enforced, audited* tools (browser, Kali-over-SSH, Windows/PowerShell) plus
  finding/reporting tools. All execution and all guardrails live here, under
  your control — not in a prompt.

```
           ┌────────────────────┐        MCP (stdio)       ┌──────────────────────┐
  run.ps1 ─▶  GitHub Copilot CLI │◀────────────────────────▶│  autosec MCP server   │
           │  (-p, json, --share)│   tool calls / results   │  (guardrails+audit)   │
           └────────────────────┘                          └──────────┬───────────┘
                                                                        │
                     ┌──────────────────────────┬────────────────────┴───────────┐
                     ▼                          ▼                                  ▼
              Browser (Playwright)        Kali VM (SSH)                   Windows PowerShell
              JS in page / network        nmap/nuclei/ffuf/…              static binary analysis
```

This keeps you provider-flexible later (any MCP-capable agent could drive the
same tools) without breaking the Copilot-only rule today.

## Layout

```
autosec/
  mcp_server.py        # the MCP tool-server Copilot talks to
  config.py            # engagement YAML (scope, test accounts, Kali)
  guardrails.py        # scope + destructive-command enforcement
  session.py           # per-run audit log + findings store
  executors/
    browser.py         # Playwright: run JS, capture console+network, login
    kali.py            # SSH to Kali, run command sets
    windows.py         # local PowerShell + fast binary triage
  reporting/report.py  # findings.jsonl -> Markdown report
  prompts/             # mission prompts: web_recon / kali_recon / desktop_static
launch/run.ps1         # Windows launcher (primary)   ·  run.sh (dev)
.mcp.json              # registers the autosec server for Copilot CLI
.github/copilot-instructions.md   # standing rules for Copilot
engagements/           # per-target configs + runs (real ones git-ignored)
```

## Prerequisites (on the Windows host)

- **GitHub Copilot CLI** signed in with your Copilot Business entitlement
  (`copilot --version`).
- **Python 3.10+**.
- Network reachability from the Windows host to the **Hyper-V Kali VM** over SSH
  (key-based auth recommended).

## Install

```bash
pip install -e .
python -m playwright install chromium
```

> `.mcp.json` runs the server as `python -m autosec.mcp_server`. On macOS you may
> need to change `"command": "python"` to `"python3"`.

## Configure an engagement

```bash
mkdir -p engagements/myapp
cp engagements/example.yaml engagements/myapp/engagement.yaml
# edit base_url, scope.allowed_hosts, test_accounts, kali.*
export AUTOSEC_USER1_PW='...'      # passwords come from env, never the YAML
```

## Run (fully autonomous)

```powershell
./launch/run.ps1 -Engagement myapp -Workflow web       # browser-console loop (MVP)
./launch/run.ps1 -Engagement myapp -Workflow kali      # terminal recon/scan loop
./launch/run.ps1 -Engagement myapp -Workflow desktop   # binary static analysis
```

The launcher sets `AUTOSEC_ENGAGEMENT`, feeds the mission prompt to Copilot, and
scopes tool permissions to the autosec server. Add `-Yolo` to use
`--allow-all-tools` if your Copilot version needs different allow-tool syntax.

## Report

```bash
autosec-report engagements/myapp/runs/<timestamp> -o report.md
```

Each run writes `engagements/<name>/runs/<ts>/` with `audit.log` (every tool
call), `findings.jsonl`, and `evidence/`. Copilot's own transcript goes to
`last-session.md`.

## Safety model

This tool is for **authorized** testing of your own test environments. Even so,
the autonomous loop is fenced:

- **Scope** — browser navigation and (planned) network actions are checked
  against `scope.allowed_hosts`; out-of-scope hosts are refused.
- **Destructive-command guardrail** — Kali/Windows executors refuse obviously
  destructive commands (fork bombs, `rm -rf /`, `mkfs`, `format`, shutdown, …).
- **Secret hygiene** — test-account passwords are injected server-side and never
  reach the model or the logs; auth headers/cookies are redacted in captures.
- **Full audit** — every action is logged; Copilot's transcript is exported.

Nothing here weakens those checks; adjust scope/guardrails in config and
`guardrails.py`.

## Status & roadmap

MVP: all three executors scaffolded; the **web browser-console loop is the
fully-built path**. Kali and Windows executors run commands and triage binaries
today; depth (tool orchestration, response-body capture, multi-account authz
matrices, OWASP WSTG/MASTG auto-mapping, PDF report) is the next layer.
