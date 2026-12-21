"""Per-run state: audit log and findings store.

Everything the agent does is appended to ``audit.log`` (JSONL); every confirmed
issue is appended to ``findings.jsonl``. Both live under
``engagements/<name>/runs/<timestamp>/`` and are git-ignored by default.

Because the CLI is invoked once per step (a fresh process each time), the
"current" run is tracked by a pointer file, ``engagements/<name>/.current-run``,
so successive ``autosec`` commands append to the same run.
"""
from __future__ import annotations

import datetime as _dt
import json
import time
from pathlib import Path


def _pointer_path(engagement_name: str) -> Path:
    return Path.cwd() / "engagements" / engagement_name / ".current-run"


class RunStore:
    def __init__(self, engagement_name: str, base_dir: Path | None = None,
                 run_dir: str | Path | None = None):
        self.engagement_name = engagement_name
        if run_dir is not None:
            self.dir = Path(run_dir)
        else:
            root = Path(base_dir) if base_dir else Path.cwd() / "engagements" / engagement_name / "runs"
            self.dir = root / _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.evidence_dir = self.dir / "evidence"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.findings_path = self.dir / "findings.jsonl"
        self.audit_path = self.dir / "audit.log"
        # resume the step counter if we are attaching to an existing run
        self._step = sum(1 for _ in self.audit_path.open(encoding="utf-8")) \
            if self.audit_path.exists() else 0

    # ---- run lifecycle -------------------------------------------------
    @classmethod
    def start_new(cls, engagement_name: str) -> "RunStore":
        store = cls(engagement_name)
        p = _pointer_path(engagement_name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(store.dir), encoding="utf-8")
        return store

    @classmethod
    def resolve(cls, engagement_name: str) -> "RunStore":
        """Attach to the current run, creating one if none is active."""
        p = _pointer_path(engagement_name)
        if p.exists():
            d = p.read_text(encoding="utf-8").strip()
            if d and Path(d).exists():
                return cls(engagement_name, run_dir=d)
        return cls.start_new(engagement_name)

    @classmethod
    def current_dir(cls, engagement_name: str) -> Path | None:
        p = _pointer_path(engagement_name)
        if p.exists():
            d = p.read_text(encoding="utf-8").strip()
            if d and Path(d).exists():
                return Path(d)
        return None

    # ---- writes --------------------------------------------------------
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
