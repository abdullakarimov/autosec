#!/usr/bin/env bash
# Launch an autonomous autosec run via the GitHub Copilot CLI (optional path).
# Best for terminal-only workflows (kali, desktop). The web workflow is best run
# in VS Code agent mode (built-in browser); the Copilot CLI has no browser.
# (Dev/parity launcher for macOS/Linux; see run.ps1 for Windows.)
#
#   ./launch/run.sh kapitalbank kali
#   ./launch/run.sh someapp desktop --yolo
set -euo pipefail

ENGAGEMENT="${1:?usage: run.sh <engagement> <web|kali|desktop> [--yolo]}"
WORKFLOW="${2:-web}"
YOLO="${3:-}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

CFG="engagements/$ENGAGEMENT/engagement.yaml"
[ -f "$CFG" ] || CFG="engagements/$ENGAGEMENT.yaml"
[ -f "$CFG" ] || { echo "Engagement config not found for '$ENGAGEMENT'"; exit 1; }
export AUTOSEC_ENGAGEMENT="$(cd "$(dirname "$CFG")" && pwd)/$(basename "$CFG")"

case "$WORKFLOW" in
  web)     PROMPT_NAME=web_recon ;;
  kali)    PROMPT_NAME=kali_recon ;;
  desktop) PROMPT_NAME=desktop_static ;;
  *) echo "workflow must be web|kali|desktop"; exit 1 ;;
esac
PROMPT="$(cat "autosec/prompts/$PROMPT_NAME.md")"

ENG_DIR="$(dirname "$AUTOSEC_ENGAGEMENT")"
SHARE="$ENG_DIR/last-session.md"

echo "autosec: engagement=$ENGAGEMENT workflow=$WORKFLOW"
echo "config : $AUTOSEC_ENGAGEMENT"
echo "transcript: $SHARE"

ARGS=(-p "$PROMPT" --output-format json --share "$SHARE")
if [ "$YOLO" = "--yolo" ]; then
  ARGS+=(--allow-all-tools)
else
  ARGS+=(--allow-tool 'shell(python:*)')
fi

copilot "${ARGS[@]}"
