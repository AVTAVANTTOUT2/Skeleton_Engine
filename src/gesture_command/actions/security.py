"""Dangerous capability approval and local API token management."""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from gesture_command.actions.models import ActionSpec, ActionType
from gesture_command.database import APP_DIR

DANGEROUS_TYPES = {ActionType.SHELL, ActionType.APPLESCRIPT}
DIRECT_TEST_FORBIDDEN = DANGEROUS_TYPES | {ActionType.MACRO}
SUSPICIOUS_SHELL = re.compile(
    r"(?:\brm\s+-[^\n]*r|\bsudo\b|\bmkfs\b|\bdd\s+if=|\bshutdown\b|\breboot\b|:\(\)\s*\{)",
    re.IGNORECASE,
)


class ActionSecurity:
    def __init__(self, allow_external_http: bool = False):
        self.allow_external_http = allow_external_http

    @staticmethod
    def is_dangerous(spec: ActionSpec) -> bool:
        if spec.type in DANGEROUS_TYPES:
            return True
        return bool(
            spec.type == ActionType.MACRO
            and spec.steps
            and any(ActionSecurity.is_dangerous(step) for step in spec.steps)
        )

    @staticmethod
    def validate_content(spec: ActionSpec) -> list[str]:
        warnings: list[str] = []
        if spec.command is not None:
            if not spec.command.strip() or len(spec.command) > 20_000 or "\x00" in spec.command:
                raise ValueError("shell command is empty, too long, or contains a NUL byte")
            if SUSPICIOUS_SHELL.search(spec.command):
                warnings.append("command contains destructive or privileged shell tokens")
        if spec.script is not None and (
            not spec.script.strip() or len(spec.script) > 100_000 or "\x00" in spec.script
        ):
            raise ValueError("AppleScript is empty, too long, or contains a NUL byte")
        if spec.type == ActionType.HTTP and spec.url is not None:
            parsed = urlparse(str(spec.url))
            if parsed.scheme not in {"http", "https"}:
                raise ValueError("HTTP actions require http or https")
        return warnings

    def ensure_http_allowed(self, spec: ActionSpec) -> None:
        if spec.url is None:
            raise ValueError("HTTP action URL is required")
        parsed = urlparse(str(spec.url))
        host = (parsed.hostname or "").lower()
        if not self.allow_external_http and host not in {"127.0.0.1", "::1", "localhost"}:
            raise PermissionError("external HTTP actions are disabled")

    @staticmethod
    def ensure_stored_approval(spec: ActionSpec, *, dangerous: bool, approved: bool) -> None:
        actual = ActionSecurity.is_dangerous(spec)
        if actual != dangerous:
            raise ValueError("dangerous flag does not match action capabilities")
        if actual and not approved:
            raise PermissionError("dangerous action has not been explicitly approved")

    @staticmethod
    def ensure_direct_test_allowed(spec: ActionSpec) -> None:
        if spec.type in DIRECT_TEST_FORBIDDEN or ActionSecurity.is_dangerous(spec):
            raise PermissionError(
                "dangerous and macro actions must be stored and approved before testing"
            )


class LocalTokenStore:
    def __init__(self, path: str | Path = APP_DIR / "api-token"):
        self.path = Path(path).expanduser()

    def get_or_create(self) -> str:
        if self.path.exists():
            token = self.path.read_text(encoding="utf-8").strip()
            if len(token) >= 32:
                return token
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        token = secrets.token_urlsafe(32)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(token + "\n", encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        return token

    def verify(self, candidate: str | None) -> bool:
        return candidate is not None and hmac.compare_digest(self.get_or_create(), candidate)


def contains_dangerous_definition(value: Any) -> bool:
    """Find executable definitions in nested export/import payloads."""
    if isinstance(value, dict):
        if value.get("type") in {item.value for item in DANGEROUS_TYPES}:
            return True
        return any(contains_dangerous_definition(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_dangerous_definition(item) for item in value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return False
        return parsed != value and contains_dangerous_definition(parsed)
    return False
