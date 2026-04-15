"""Regex-based secret masking for session logs."""
from __future__ import annotations

import re
from typing import Iterable

MASK = "***MASKED***"


class Masker:
    def __init__(self, patterns: Iterable[dict]):
        self._compiled: list[tuple[str, re.Pattern]] = []
        for p in patterns:
            name = p["name"]
            regex = p["regex"]
            self._compiled.append((name, re.compile(regex)))

    def mask(self, text: str) -> str:
        if not text:
            return text
        for _name, rx in self._compiled:
            text = rx.sub(MASK, text)
        return text


def _self_test() -> None:
    patterns = [
        {"name": "api_key", "regex": r'(?i)(api[_-]?key|access[_-]?key|secret[_-]?key|auth[_-]?token)["\s:=]+[A-Za-z0-9_\-]{16,}'},
        {"name": "bearer", "regex": r"Bearer\s+[A-Za-z0-9_\-\.=]+"},
        {"name": "aws_access_key", "regex": r"AKIA[0-9A-Z]{16}"},
        {"name": "password", "regex": r'(?i)password["\s:=]+[^\s"]{4,}'},
        {"name": "github_token", "regex": r"gh[pousr]_[A-Za-z0-9]{36,}"},
    ]
    m = Masker(patterns)
    cases = [
        ('api_key="sk_live_abcdef1234567890xyz"', "sk_live_abcdef1234567890xyz"),
        ("Authorization: Bearer eyJhbGciOi.JIUzI1Ni.signature", "eyJhbGciOi"),
        ("use AKIAIOSFODNN7EXAMPLE here", "AKIAIOSFODNN7EXAMPLE"),
        ('password: "hunter2345"', "hunter2345"),
        ("token ghp_abcdefghijklmnopqrstuvwxyz0123456789ABC", "ghp_abcdefghij"),
    ]
    failed = []
    for raw, secret in cases:
        out = m.mask(raw)
        if secret in out:
            failed.append((raw, out))
    if failed:
        for raw, out in failed:
            print(f"FAIL: {raw!r} → {out!r}")
        raise SystemExit(1)
    print("mask.py self-test: ok")


if __name__ == "__main__":
    _self_test()
