"""Turn a run's findings.jsonl into a Markdown report.

Usage:
    autosec-report engagements/example/runs/20260101-120000
    python -m autosec.reporting.report <run-dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _load(run_dir: Path) -> list[dict]:
    fp = run_dir / "findings.jsonl"
    if not fp.exists():
        return []
    out = []
    for line in fp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def build_markdown(run_dir: Path) -> str:
    findings = _load(run_dir)
    findings.sort(key=lambda f: _SEV_ORDER.get(str(f.get("severity", "info")).lower(), 5))
    lines: list[str] = []
    lines.append(f"# Security test report — {run_dir.parent.parent.name}")
    lines.append("")
    lines.append(f"Run: `{run_dir.name}`  ·  Findings: **{len(findings)}**")
    lines.append("")

    counts: dict[str, int] = {}
    for f in findings:
        sev = str(f.get("severity", "info")).lower()
        counts[sev] = counts.get(sev, 0) + 1
    if counts:
        summary = ", ".join(f"{k}: {counts[k]}" for k in sorted(counts, key=lambda s: _SEV_ORDER.get(s, 5)))
        lines.append(f"**Summary —** {summary}")
        lines.append("")

    if not findings:
        lines.append("_No findings recorded for this run._")
        return "\n".join(lines) + "\n"

    for f in findings:
        sev = str(f.get("severity", "info")).upper()
        lines.append(f"## [{sev}] {f.get('title', 'Untitled')}  ({f.get('id','')})")
        if f.get("owasp_ref"):
            lines.append(f"**OWASP:** {f['owasp_ref']}")
        if f.get("affected"):
            lines.append(f"**Affected:** {f['affected']}")
        lines.append("")
        if f.get("description"):
            lines.append(str(f["description"]))
            lines.append("")
        if f.get("evidence"):
            lines.append("**Evidence**")
            lines.append("```")
            lines.append(str(f["evidence"]))
            lines.append("```")
        if f.get("recommendation"):
            lines.append(f"**Recommendation:** {f['recommendation']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render autosec findings to Markdown.")
    ap.add_argument("run_dir", help="Path to a run directory (…/runs/<timestamp>)")
    ap.add_argument("-o", "--output", help="Write to this file instead of stdout")
    args = ap.parse_args(argv)

    run_dir = Path(args.run_dir).expanduser()
    if not run_dir.exists():
        print(f"error: run dir not found: {run_dir}", file=sys.stderr)
        return 1
    md = build_markdown(run_dir)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
