"""Per-run state: audit log and findings store.

Everything the agent does is appended to ``audit.log`` (JSONL); every confirmed
issue is appended to ``findings.jsonl``. Both live under
``engagements/<name>/runs/<timestamp>/`` and are git-ignored by default.
"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path


class RunStore:
    def __init__(self, engagement_name: str, base_dir: Path | None = None):
        root = (base_dir or Path.cwd() / "engagements" / engagement_name / "runs")
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.dir = root / stamp
        self.evidence_dir = self.dir / "evidence"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.findings_path = self.dir / "findings.jsonl"
        self.audit_path = self.dir / "audit.log"
        self._step = 0

    def audit(self, kind: str, data: dict) -> int:
        self._step += 1
        rec = {"ts": time.time(), "step": self._step, "kind": kind}
        rec.update(data)
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return self._step

    def finding(self, record: dict) -> str:
        rec = {"ts": time.time(), "id": f"F-{int(time.time()*1000) % 1_000_000:06d}"}
        rec.update(record)
        with self.findings_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec["id"]

    def evidence_file(self, name: str) -> Path:
        return self.evidence_dir / name
