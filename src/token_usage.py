#!/usr/bin/env python3
"""Record, reconcile, and publish best-known per-edition token usage."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from privacy import scan_value


ROOT = Path(__file__).resolve().parents[1]
STATUSES = {"measured", "estimated"}
ROLE_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class TokenUsageError(ValueError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TokenUsageError(f"Missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise TokenUsageError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise TokenUsageError(f"Expected a JSON object in {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def resolve_edition(root: Path, value: str | Path) -> Path:
    direct = Path(value)
    edition = direct.resolve() if direct.is_dir() else (root / "editions" / str(value)).resolve()
    editions_root = (root / "editions").resolve()
    if not edition.is_dir() or editions_root not in edition.parents:
        raise TokenUsageError(f"Edition not found under editions/: {value}")
    return edition


def _display(total_tokens: int, status: str) -> str:
    if total_tokens >= 1_000_000:
        value = f"{total_tokens / 1_000_000:.2f}M".rstrip("0").rstrip(".")
    elif total_tokens >= 10_000:
        value = f"{total_tokens / 1_000:.1f}K".rstrip("0").rstrip(".")
    else:
        value = f"{total_tokens:,}"
    marker = "MEASURED" if status == "measured" else ("MIXED" if status == "mixed" else "EST.")
    prefix = "" if status == "measured" else "~"
    return f"TOKEN USE {prefix}{value} {marker}"


def record_usage(
    root: Path,
    edition: Path,
    *,
    role: str,
    total_tokens: int,
    status: str,
    basis: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    cached_input_tokens: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    edition = resolve_edition(root, edition)
    if not ROLE_PATTERN.fullmatch(role):
        raise TokenUsageError("Role must use a lowercase dash-separated identifier")
    if status not in STATUSES:
        raise TokenUsageError(f"Status must be one of: {sorted(STATUSES)}")
    if not isinstance(total_tokens, int) or total_tokens < 0:
        raise TokenUsageError("Total tokens must be a non-negative integer")
    basis = basis.strip()
    if not basis:
        raise TokenUsageError("Token usage requires a measurement or estimation basis")
    breakdown = {
        key: value
        for key, value in {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "reasoning_tokens": reasoning_tokens,
            "cached_input_tokens": cached_input_tokens,
        }.items()
        if value is not None
    }
    if any(not isinstance(value, int) or value < 0 for value in breakdown.values()):
        raise TokenUsageError("Token breakdown values must be non-negative integers")
    record = {
        "schema_version": 1,
        "edition": edition.name,
        "role": role,
        "status": status,
        "total_tokens": total_tokens,
        "basis": basis,
        "breakdown": breakdown,
        "recorded_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
    }
    issues = scan_value(record)
    if issues:
        raise TokenUsageError(f"Privacy lint failed for token record: {issues[0].kind}")
    path = edition / "reports" / "token-usage-parts" / f"{role}.json"
    _write_json(path, record)
    return record


def _fallback_estimate(edition: Path) -> tuple[int, str]:
    visible_characters = 0
    file_count = 0
    excluded = {"token-usage.json"}
    for path in edition.rglob("*"):
        if not path.is_file() or path.name in excluded or "token-usage-parts" in path.parts:
            continue
        if path.suffix.casefold() not in {".json", ".jsonl", ".md", ".txt", ".html"}:
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "content.json":
            try:
                content = json.loads(text)
                if isinstance(content, dict) and isinstance(content.get("meta"), dict):
                    content["meta"].pop("token_usage", None)
                text = json.dumps(content, ensure_ascii=False)
            except json.JSONDecodeError:
                pass
        visible_characters += len(text)
        file_count += 1
    # Four characters per token is a common rough English-language conversion.
    # The 2.5x factor acknowledges prompts, instructions, and deliberation that may
    # not survive as edition artifacts. The uncertainty remains explicit on paper.
    estimate = max(1_000, int(math.ceil((visible_characters / 4) * 2.5 / 100) * 100))
    basis = (
        f"Fallback estimate from {visible_characters:,} retained characters across {file_count} edition files, "
        "using four characters per token and a 2.5x allowance for unretained prompts and deliberation."
    )
    return estimate, basis


def reconcile_usage(root: Path, edition: Path, *, now: datetime | None = None) -> dict[str, Any]:
    edition = resolve_edition(root, edition)
    parts_dir = edition / "reports" / "token-usage-parts"
    records = [_read_json(path) for path in sorted(parts_dir.glob("*.json"))] if parts_dir.is_dir() else []
    for record in records:
        if record.get("edition") != edition.name or record.get("status") not in STATUSES:
            raise TokenUsageError("Token usage part has an invalid edition or status")
        if not isinstance(record.get("total_tokens"), int) or record["total_tokens"] < 0:
            raise TokenUsageError("Token usage part has an invalid total")
    if records:
        total = sum(record["total_tokens"] for record in records)
        measured = sum(record["status"] == "measured" for record in records)
        estimated = len(records) - measured
        status = "measured" if measured == len(records) else ("estimated" if estimated == len(records) else "mixed")
        basis = f"Summed {len(records)} role reports: {measured} measured and {estimated} estimated."
        coverage = [
            {
                "role": record["role"],
                "status": record["status"],
                "total_tokens": record["total_tokens"],
                "basis": record["basis"],
            }
            for record in records
        ]
    else:
        total, basis = _fallback_estimate(edition)
        status = "estimated"
        coverage = []
    reconciled_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    report = {
        "schema_version": 1,
        "edition": edition.name,
        "total_tokens": total,
        "status": status,
        "display": _display(total, status),
        "basis": basis,
        "contributors": len(records),
        "coverage": coverage,
        "reconciled_at": reconciled_at,
        "caveat": "Token totals are best-known usage, not a price. Cached-token accounting and hidden platform work vary by provider.",
    }
    issues = scan_value(report)
    if issues:
        raise TokenUsageError(f"Privacy lint failed for token report: {issues[0].kind}")
    _write_json(edition / "reports" / "token-usage.json", report)

    content_path = edition / "content.json"
    if content_path.is_file():
        content = _read_json(content_path)
        content.setdefault("meta", {})["token_usage"] = {
            "total_tokens": total,
            "status": status,
            "display": report["display"],
            "basis": basis,
            "reconciled_at": reconciled_at,
        }
        _write_json(content_path, content)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record and reconcile per-edition token usage")
    subparsers = parser.add_subparsers(dest="command", required=True)
    record_parser = subparsers.add_parser("record", help="Record one role's measured or estimated total")
    record_parser.add_argument("--edition", required=True)
    record_parser.add_argument("--role", required=True)
    record_parser.add_argument("--total", required=True, type=int)
    record_parser.add_argument("--status", choices=sorted(STATUSES), required=True)
    record_parser.add_argument("--basis", required=True)
    record_parser.add_argument("--input", type=int)
    record_parser.add_argument("--output", type=int)
    record_parser.add_argument("--reasoning", type=int)
    record_parser.add_argument("--cached-input", type=int)
    reconcile_parser = subparsers.add_parser("reconcile", help="Create the printed edition total")
    reconcile_parser.add_argument("--edition", required=True)
    args = parser.parse_args(argv)
    try:
        edition = resolve_edition(ROOT, args.edition)
        if args.command == "record":
            result = record_usage(
                ROOT,
                edition,
                role=args.role,
                total_tokens=args.total,
                status=args.status,
                basis=args.basis,
                input_tokens=args.input,
                output_tokens=args.output,
                reasoning_tokens=args.reasoning,
                cached_input_tokens=args.cached_input,
            )
        else:
            result = reconcile_usage(ROOT, edition)
        print(json.dumps(result, indent=2))
    except TokenUsageError as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, indent=2), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
