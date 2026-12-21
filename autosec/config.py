"""Engagement configuration.

An engagement YAML describes a single testing target: its scope, test accounts,
and the Kali box used for terminal work. Secrets are referenced indirectly
(``env:VAR`` or ``file:/path``) so the config itself can be committed without
leaking credentials. Passwords are resolved server-side and are NEVER returned
to the model.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field


def resolve_secret(value: Optional[str]) -> str:
    """Resolve an ``env:``/``file:`` indirection to its actual value."""
    if not value:
        return ""
    if value.startswith("env:"):
        return os.environ.get(value[4:], "")
    if value.startswith("file:"):
        p = Path(value[5:]).expanduser()
        return p.read_text(encoding="utf-8").strip() if p.exists() else ""
    return value


class TestAccount(BaseModel):
    id: str
    username: str
    password: str = ""  # literal, or env:/file: indirection
    role: str = "user"
    notes: str = ""

    def resolved_password(self) -> str:
        return resolve_secret(self.password)


class Target(BaseModel):
    type: Literal["web", "desktop"] = "web"
    base_url: Optional[str] = None
    binaries_dir: Optional[str] = None  # desktop: folder of installers/executables/archives


class Scope(BaseModel):
    allowed_hosts: list[str] = Field(default_factory=list)   # fnmatch patterns
    out_of_scope: list[str] = Field(default_factory=list)    # fnmatch patterns (take precedence)


class KaliConfig(BaseModel):
    host: Optional[str] = None
    port: int = 22
    user: str = "kali"
    key_file: Optional[str] = None
    password: Optional[str] = None  # literal, or env:/file: indirection

    def resolved_password(self) -> str:
        return resolve_secret(self.password)


class Limits(BaseModel):
    max_steps: int = 200
    max_minutes: int = 60


class Engagement(BaseModel):
    engagement: str
    target: Target = Field(default_factory=Target)
    scope: Scope = Field(default_factory=Scope)
    test_accounts: list[TestAccount] = Field(default_factory=list)
    kali: KaliConfig = Field(default_factory=KaliConfig)
    limits: Limits = Field(default_factory=Limits)
    config_path: Optional[str] = None

    @classmethod
    def load(cls, path: str | os.PathLike) -> "Engagement":
        p = Path(path).expanduser()
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        eng = cls(**data)
        eng.config_path = str(p.resolve())
        return eng

    def account(self, account_id: str) -> Optional[TestAccount]:
        return next((a for a in self.test_accounts if a.id == account_id), None)

    def public_summary(self) -> dict:
        """Model-safe view of the engagement. Contains NO passwords."""
        return {
            "engagement": self.engagement,
            "target": self.target.model_dump(exclude_none=True),
            "scope": self.scope.model_dump(),
            "test_accounts": [
                {"id": a.id, "username": a.username, "role": a.role, "notes": a.notes}
                for a in self.test_accounts
            ],
            "limits": self.limits.model_dump(),
        }
