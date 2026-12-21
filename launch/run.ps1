<#
.SYNOPSIS
  Launch an autonomous autosec run via the GitHub Copilot CLI (optional path).

.DESCRIPTION
  This is the Copilot-CLI launcher, best for the terminal-only workflows (kali,
  desktop), where the agent calls `python -m autosec ...`. The *web* workflow is
  best run in VS Code agent mode, whose built-in browser tools drive the browser
  (the Copilot CLI has no browser). See the README.

.EXAMPLE
  ./launch/run.ps1 -Engagement kapitalbank -Workflow kali
  ./launch/run.ps1 -Engagement someapp -Workflow desktop -Yolo
#>
param(
  [Parameter(Mandatory = $true)][string]$Engagement,
  [ValidateSet('web', 'kali', 'desktop')][string]$Workflow = 'web',
  [switch]$Yolo  # use --allow-all-tools instead of scoping to the autosec server
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Locate the engagement config.
$cfg = Join-Path $root "engagements/$Engagement/engagement.yaml"
if (-not (Test-Path $cfg)) { $cfg = Join-Path $root "engagements/$Engagement.yaml" }
if (-not (Test-Path $cfg)) { throw "Engagement config not found for '$Engagement' (looked in engagements/$Engagement/engagement.yaml and engagements/$Engagement.yaml)" }
$env:AUTOSEC_ENGAGEMENT = (Resolve-Path $cfg).Path

# Pick the mission prompt.
$promptName = @{ web = 'web_recon'; kali = 'kali_recon'; desktop = 'desktop_static' }[$Workflow]
$promptFile = Join-Path $root "autosec/prompts/$promptName.md"
$prompt = Get-Content -Raw $promptFile

# Audit transcript (git-ignored).
$engDir = Split-Path -Parent $env:AUTOSEC_ENGAGEMENT
$share = Join-Path $engDir 'last-session.md'

Write-Host "autosec: engagement=$Engagement workflow=$Workflow" -ForegroundColor Cyan
Write-Host "config : $env:AUTOSEC_ENGAGEMENT"
Write-Host "transcript: $share`n"

$copilotArgs = @('-p', $prompt, '--output-format', 'json', '--share', $share)
if ($Yolo) {
  $copilotArgs += '--allow-all-tools'
} else {
  # The agent drives everything through `python -m autosec ...`, so allow the
  # python shell tool. Adjust the allow-tool syntax to your Copilot CLI version
  # (`copilot --help`) or use -Yolo.
  $copilotArgs += @('--allow-tool', 'shell(python:*)')
}

copilot @copilotArgs
