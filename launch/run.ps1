<#
.SYNOPSIS
  Launch an autonomous autosec run driven by GitHub Copilot CLI.

.EXAMPLE
  ./launch/run.ps1 -Engagement example -Workflow web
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
  # Scope permissions to the autosec MCP server. If your Copilot CLI version
  # uses different allow-tool syntax for MCP tools, run `copilot --help` and
  # adjust, or use -Yolo.
  $copilotArgs += @('--allow-tool', 'autosec')
}

copilot @copilotArgs
