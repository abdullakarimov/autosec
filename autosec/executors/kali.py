"""Kali executor: run command sets on the Hyper-V Kali VM over SSH.

Commands are checked against the destructive-command guardrail before running.
A single SSH connection is reused for the session. Blocking paramiko calls are
driven from the MCP server via ``asyncio.to_thread``.
"""
from __future__ import annotations

from pathlib import Path

from ..config import KaliConfig
from ..guardrails import check_command
from .. import util


class KaliSession:
    def __init__(self, cfg: KaliConfig):
        self.cfg = cfg
        self._client = None

    def _connect(self):
        import paramiko

        if not self.cfg.host:
            raise RuntimeError(
                "No Kali host configured. Set kali.host (and key_file or password) "
                "in the engagement YAML."
            )
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs: dict = {
            "hostname": self.cfg.host,
            "port": self.cfg.port,
            "username": self.cfg.user,
            "timeout": 20,
        }
        if self.cfg.key_file:
            kwargs["key_filename"] = str(Path(self.cfg.key_file).expanduser())
        pw = self.cfg.resolved_password()
        if pw:
            kwargs["password"] = pw
        client.connect(**kwargs)
        self._client = client

    def exec(self, command: str, timeout: int = 180) -> dict:
        check_command(command)
        if self._client is None:
            self._connect()
        _, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        code = stdout.channel.recv_exit_status()
        return {
            "exit_code": code,
            "stdout": util.truncate(out, 24000),
            "stderr": util.truncate(err, 8000),
        }

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None
