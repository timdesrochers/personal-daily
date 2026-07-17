#!/usr/bin/env python3
"""Privacy linting for reduced newsroom artifacts and final content."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


FORBIDDEN_KEYS = {
    "account_number",
    "booking_reference",
    "card_number",
    "credential",
    "credentials",
    "email_address",
    "password",
    "phone_number",
    "private_address",
    "raw_message",
    "raw_message_body",
    "seat_number",
    "token",
    "tracking_url",
    "verification_code",
}

TEXT_PATTERNS = {
    "email address": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    "phone number": re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b"),
    "home-directory path": re.compile(r"(?:/Users/|/home/)[^\s/]+/"),
    "probable card number": re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"),
    "credential-like URL parameter": re.compile(r"[?&](?:access_token|api_key|password|token)=[^&\s]+", re.I),
}


@dataclass(frozen=True)
class PrivacyIssue:
    location: str
    kind: str
    detail: str


def _walk(value: Any, location: str = "$") -> Iterable[tuple[str, Any]]:
    yield location, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child, f"{location}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{location}[{index}]")


def scan_value(value: Any) -> list[PrivacyIssue]:
    issues: list[PrivacyIssue] = []
    for location, child in _walk(value):
        if isinstance(child, dict):
            for key in child:
                if key.casefold() in FORBIDDEN_KEYS:
                    issues.append(PrivacyIssue(location, "forbidden key", key))
        if isinstance(child, str):
            for kind, pattern in TEXT_PATTERNS.items():
                match = pattern.search(child)
                if match:
                    redacted = match.group(0)
                    if len(redacted) > 24:
                        redacted = redacted[:21] + "..."
                    issues.append(PrivacyIssue(location, kind, redacted))
    return issues


def scan_text(text: str, location: str = "text") -> list[PrivacyIssue]:
    issues: list[PrivacyIssue] = []
    for kind, pattern in TEXT_PATTERNS.items():
        for match in pattern.finditer(text):
            redacted = match.group(0)
            if len(redacted) > 24:
                redacted = redacted[:21] + "..."
            issues.append(PrivacyIssue(location, kind, redacted))
    return issues


def scan_file(path: Path) -> list[PrivacyIssue]:
    if path.suffix.casefold() not in {".json", ".md", ".txt", ".html", ".yaml", ".yml"}:
        return []
    return scan_text(path.read_text(encoding="utf-8"), str(path))
