#!/usr/bin/env python3
"""First-run, newsroom workspace, demo, audit, and feedback commands."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import generate
from privacy import PrivacyIssue, scan_file, scan_value


ROOT = Path(__file__).resolve().parents[1]
CONFIG_NAMES = ("profile", "privacy", "sources", "relationships", "retention", "newsroom")
DESKS = ("personal", "money", "public", "standards")
FACT_REQUIRED = {
    "id",
    "claim",
    "source",
    "observed_at",
    "fresh_until",
    "confidence",
    "sensitivity",
    "inference",
}


class AuditError(ValueError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AuditError(f"Missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise AuditError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise AuditError(f"Expected a JSON object in {path}")
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_config(root: Path, name: str, *, allow_example: bool = False) -> dict[str, Any]:
    private = root / ".timely" / f"{name}.json"
    if private.is_file():
        return read_json(private)
    if allow_example:
        return read_json(root / "config" / f"{name}.example.json")
    raise AuditError(f"Run `python3 src/timely.py init` before using private configuration: {private}")


def init_workspace(root: Path, *, force: bool = False) -> list[Path]:
    target = root / ".timely"
    target.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    for name in CONFIG_NAMES:
        source = root / "config" / f"{name}.example.json"
        destination = target / f"{name}.json"
        if destination.exists() and not force:
            continue
        shutil.copyfile(source, destination)
        created.append(destination)
    (target / "feedback").mkdir(exist_ok=True)
    return created


def _prompt(label: str, default: str) -> str:
    value = input(f"{label} [{default}]: ").strip()
    return value or default


def interactive_customize(root: Path) -> None:
    profile_path = root / ".timely" / "profile.json"
    privacy_path = root / ".timely" / "privacy.json"
    sources_path = root / ".timely" / "sources.json"
    profile = read_json(profile_path)
    privacy = read_json(privacy_path)
    reader = profile["reader"]
    edition = profile["edition"]

    reader["display_name"] = _prompt("Reader display name", reader["display_name"])
    reader["masthead"] = _prompt("Newspaper masthead", reader["masthead"])
    reader["place"] = _prompt("Edition place", reader["place"])
    timezone_name = _prompt("IANA timezone", reader["timezone"])
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise AuditError(f"Unknown timezone: {timezone_name}") from exc
    reader["timezone"] = timezone_name
    units = _prompt("Units (metric or imperial)", reader["units"]).casefold()
    if units not in {"metric", "imperial"}:
        raise AuditError(f"Unsupported units: {units}")
    reader["units"] = units
    time_format = _prompt("Time format (24-hour or 12-hour)", reader["time_format"]).casefold()
    if time_format not in {"24-hour", "12-hour"}:
        raise AuditError(f"Unsupported time format: {time_format}")
    reader["time_format"] = time_format
    audience = _prompt("Audience (reader_only, household, or custom)", edition["audience"]).casefold()
    if audience not in {"reader_only", "household", "custom"}:
        raise AuditError(f"Unsupported audience: {audience}")
    edition["audience"] = audience
    privacy["audience"] = audience
    cutoff = _prompt("Default edition cutoff", edition["default_cutoff"])
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cutoff):
        raise AuditError(f"Cutoff must be a 24-hour HH:MM value: {cutoff}")
    edition["default_cutoff"] = cutoff
    write_json(profile_path, profile)
    write_json(privacy_path, privacy)

    sources = read_json(sources_path)
    available = sorted(sources.get("capabilities", {}))
    requested = _prompt("Enable capabilities, comma-separated, or none", "none")
    if requested.casefold() != "none":
        selected = [item.strip() for item in requested.split(",") if item.strip()]
        unknown = sorted(set(selected) - set(available))
        if unknown:
            raise AuditError(f"Unknown capabilities: {unknown}. Available: {available}")
        for capability in selected:
            provider = _prompt(f"Provider label for {capability}", "manual")
            sources["capabilities"][capability]["enabled"] = True
            sources["capabilities"][capability]["provider"] = provider
    write_json(sources_path, sources)


def _command_status(name: str) -> dict[str, Any]:
    found = shutil.which(name)
    return {"available": bool(found), "path": found}


def doctor(root: Path) -> dict[str, Any]:
    config_status: dict[str, Any] = {}
    for name in CONFIG_NAMES:
        path = root / ".timely" / f"{name}.json"
        try:
            value = read_json(path)
            config_status[name] = {"status": "ready", "path": str(path.relative_to(root))}
            if name == "profile":
                reader = value.get("reader", {})
                if reader.get("display_name") == "Reader" or reader.get("place") == "Your City":
                    config_status[name] = {
                        "status": "needs_customization",
                        "path": str(path.relative_to(root)),
                        "detail": "Replace the sample reader name and place.",
                    }
            if name == "sources":
                invalid = [
                    capability
                    for capability, item in value.get("capabilities", {}).items()
                    if item.get("enabled") and not item.get("provider")
                ]
                if invalid:
                    config_status[name] = {
                        "status": "invalid",
                        "path": str(path.relative_to(root)),
                        "detail": f"Enabled capabilities need providers: {invalid}",
                    }
        except AuditError as exc:
            config_status[name] = {"status": "missing_or_invalid", "detail": str(exc)}

    if config_status["profile"]["status"] in {"ready", "needs_customization"} and config_status["privacy"]["status"] == "ready":
        profile_audience = read_json(root / ".timely" / "profile.json").get("edition", {}).get("audience")
        privacy_audience = read_json(root / ".timely" / "privacy.json").get("audience")
        if profile_audience != privacy_audience:
            config_status["privacy"] = {
                "status": "invalid",
                "path": ".timely/privacy.json",
                "detail": "Privacy audience must match profile edition audience.",
            }

    capabilities: dict[str, Any] = {}
    if config_status["sources"]["status"] == "ready":
        sources = read_json(root / ".timely" / "sources.json")
        for name, item in sources.get("capabilities", {}).items():
            capabilities[name] = {
                "enabled": bool(item.get("enabled")),
                "provider": item.get("provider"),
                "owner": item.get("owner"),
                "mode": item.get("mode"),
            }

    production_commands = {
        name: _command_status(name)
        for name in ("python3", "pdftoppm", "magick", "img2pdf", "qpdf", "pdfinfo", "pdffonts", "pdfimages", "pdftotext")
    }
    chrome = next(
        (shutil.which(name) for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable") if shutil.which(name)),
        None,
    )
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome and mac_chrome.is_file():
        chrome = str(mac_chrome)

    initialized = all(item["status"] == "ready" for item in config_status.values())
    installed = all(item["status"] in {"ready", "needs_customization"} for item in config_status.values())
    enabled = [name for name, item in capabilities.items() if item["enabled"]]
    return {
        "status": "READY" if initialized else ("CUSTOMIZATION_REQUIRED" if installed else "SETUP_REQUIRED"),
        "config": config_status,
        "capabilities": capabilities,
        "enabled_capabilities": enabled,
        "reporting_mode": "connected_or_manual" if enabled else "manual_or_demo",
        "agent_runtime_verification_required": bool(enabled),
        "production": {"commands": production_commands, "chrome": chrome, "full_build_ready": bool(chrome) and all(item["available"] for item in production_commands.values())},
    }


def _parse_date(value: str | None) -> date:
    if not value or value == "today":
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AuditError(f"Invalid edition date: {value}") from exc


def _next_slug(root: Path, edition_date: date, mode: str) -> str:
    prefix = f"{edition_date.isoformat()}-{mode}-"
    existing = {path.name for path in (root / "editions").glob(f"{prefix}*") if path.is_dir()}
    index = 1
    while f"{prefix}{index:03d}" in existing:
        index += 1
    return f"{prefix}{index:03d}"


def _cutoff_for(profile: dict[str, Any], edition_date: date) -> datetime:
    reader = profile["reader"]
    cutoff_text = profile["edition"]["default_cutoff"]
    hour, minute = (int(value) for value in cutoff_text.split(":"))
    try:
        tz = ZoneInfo(reader["timezone"])
    except ZoneInfoNotFoundError as exc:
        raise AuditError(f"Unknown timezone in profile: {reader['timezone']}") from exc
    return datetime.combine(edition_date, time(hour, minute), tzinfo=tz)


def _desk_assignment(desk: str, slug: str, cutoff: str, sources: dict[str, Any]) -> str:
    role_file = {
        "personal": "agents/personal-reporter.md",
        "money": "agents/money-opportunities-reporter.md",
        "public": "agents/public-service-reporter.md",
        "standards": "agents/standards-privacy-editor.md",
    }[desk]
    owned = [
        name
        for name, item in sources.get("capabilities", {}).items()
        if item.get("owner") == desk and item.get("enabled")
    ]
    capability_text = ", ".join(owned) if owned else "none configured; use manual evidence or report unavailable"
    return f"""# {desk.title()} desk assignment

- Edition: `{slug}`
- Cutoff: `{cutoff}`
- Persona: `{role_file}`
- Enabled capabilities owned by this desk: {capability_text}

Read the persona, newsroom source contract, private profile and privacy policy. Write only `memo.md` and `snapshot.json` in this directory. Use `schemas/desk-snapshot.schema.json`. Do not modify final content or another desk's files.
"""


def new_edition(root: Path, edition_date: date, *, mode: str = "manual", allow_example: bool = False) -> Path:
    profile = load_config(root, "profile", allow_example=allow_example)
    privacy = load_config(root, "privacy", allow_example=allow_example)
    sources = load_config(root, "sources", allow_example=allow_example)
    if mode == "connected" and not any(item.get("enabled") for item in sources.get("capabilities", {}).values()):
        raise AuditError("Connected mode requires at least one enabled source capability; use manual mode otherwise.")
    slug = _next_slug(root, edition_date, mode)
    edition = root / "editions" / slug
    for path in [edition / "reports", edition / "production", edition / "assets", edition / "source"]:
        path.mkdir(parents=True, exist_ok=True)
    cutoff = _cutoff_for(profile, edition_date).isoformat()
    desks: dict[str, Any] = {}
    for desk in DESKS:
        desk_dir = edition / "desks" / desk
        desk_dir.mkdir(parents=True, exist_ok=True)
        (desk_dir / "assignment.md").write_text(_desk_assignment(desk, slug, cutoff, sources), encoding="utf-8")
        desks[desk] = {"status": "assigned", "cutoff": None}

    manifest = {
        "schema_version": 1,
        "slug": slug,
        "date": edition_date.isoformat(),
        "status": "reporting",
        "mode": mode,
        "audience": profile["edition"]["audience"],
        "timezone": profile["reader"]["timezone"],
        "data_cutoff": cutoff,
        "profile_version": profile["schema_version"],
        "privacy_version": privacy["schema_version"],
        "desks": desks,
        "blind_spots": [],
        "release": {},
    }
    write_json(edition / "edition.json", manifest)
    (edition / "reports" / "editor-decisions.md").write_text(
        "# Managing editor decisions\n\nSTATUS: PENDING REPORTING\n\nRecord authority, selections, exclusions, conflicts, freshness limits, privacy reductions and blind spots.\n",
        encoding="utf-8",
    )
    (edition / "sources.md").write_text(
        f"# Source cut for {slug}\n\nData cutoff: {cutoff}\n\nDesk reports are pending.\n",
        encoding="utf-8",
    )
    return edition


def _parse_datetime(value: Any, location: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str):
        raise AuditError(f"Expected ISO datetime at {location}")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuditError(f"Invalid ISO datetime at {location}: {value}") from exc


def validate_snapshot(snapshot: dict[str, Any], path: Path) -> None:
    required = {"schema_version", "edition", "desk", "cutoff", "providers", "facts", "blind_spots", "reuse_next_edition"}
    missing = sorted(required - snapshot.keys())
    if missing:
        raise AuditError(f"Missing snapshot fields in {path}: {missing}")
    if snapshot["schema_version"] != 1 or snapshot["desk"] not in DESKS:
        raise AuditError(f"Unsupported snapshot header in {path}")
    _parse_datetime(snapshot["cutoff"], f"{path}:cutoff")
    if not isinstance(snapshot["providers"], list) or not isinstance(snapshot["facts"], list):
        raise AuditError(f"Snapshot providers and facts must be lists in {path}")
    for index, provider in enumerate(snapshot["providers"]):
        if not isinstance(provider, dict) or not {"capability", "provider", "status"} <= provider.keys():
            raise AuditError(f"Invalid provider record in {path} at index {index}")
        if provider["status"] not in {"checked", "unavailable", "disabled", "failed", "manual"}:
            raise AuditError(f"Invalid provider status in {path}: {provider['status']}")
    ids: list[str] = []
    for index, fact in enumerate(snapshot["facts"]):
        missing_fact = sorted(FACT_REQUIRED - fact.keys())
        if missing_fact:
            raise AuditError(f"Missing fact fields in {path} fact {index}: {missing_fact}")
        fact_id = fact["id"]
        if not isinstance(fact_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fact_id):
            raise AuditError(f"Invalid fact ID in {path}: {fact_id}")
        ids.append(fact_id)
        if not isinstance(fact["claim"], str) or not fact["claim"].strip() or not isinstance(fact["source"], str) or not fact["source"].strip():
            raise AuditError(f"Fact claim and source must be nonempty for {fact_id}")
        _parse_datetime(fact["observed_at"], f"{path}:{fact_id}:observed_at")
        _parse_datetime(fact["fresh_until"], f"{path}:{fact_id}:fresh_until", nullable=True)
        if fact["confidence"] not in {"high", "medium", "low"}:
            raise AuditError(f"Invalid confidence for {fact_id}")
        if fact["sensitivity"] not in {"public", "personal", "sensitive", "restricted"}:
            raise AuditError(f"Invalid sensitivity for {fact_id}")
        if not isinstance(fact["inference"], bool):
            raise AuditError(f"Inference must be boolean for {fact_id}")
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise AuditError(f"Duplicate fact IDs in {path}: {duplicates}")
    privacy_issues = scan_value(snapshot)
    if privacy_issues:
        issue = privacy_issues[0]
        raise AuditError(f"Privacy lint failed in {path} at {issue.location}: {issue.kind}")


def resolve_edition(root: Path, value: str) -> Path:
    direct = Path(value)
    if direct.is_dir():
        candidate = direct.resolve()
    else:
        candidate = (root / "editions" / value).resolve()
    editions_root = (root / "editions").resolve()
    if not candidate.is_dir() or editions_root not in candidate.parents:
        raise AuditError(f"Edition not found under editions/: {value}")
    return candidate


def audit_edition(root: Path, edition: Path) -> dict[str, Any]:
    manifest = read_json(edition / "edition.json")
    if manifest.get("slug") != edition.name:
        raise AuditError("Edition slug does not match its directory")
    if manifest.get("status") not in {"standards_review", "approved", "production", "complete"}:
        raise AuditError(f"Edition is not ready for audit: {manifest.get('status')}")

    desk_results: dict[str, Any] = {}
    all_fact_ids: list[str] = []
    for desk in DESKS:
        memo = edition / "desks" / desk / "memo.md"
        snapshot_path = edition / "desks" / desk / "snapshot.json"
        if not memo.is_file():
            raise AuditError(f"Missing desk memo: {memo}")
        snapshot = read_json(snapshot_path)
        validate_snapshot(snapshot, snapshot_path)
        if snapshot["edition"] != edition.name or snapshot["desk"] != desk:
            raise AuditError(f"Snapshot identity mismatch: {snapshot_path}")
        all_fact_ids.extend(fact["id"] for fact in snapshot["facts"])
        desk_results[desk] = {"facts": len(snapshot["facts"]), "cutoff": snapshot["cutoff"]}

    duplicate_fact_ids = sorted({item for item in all_fact_ids if all_fact_ids.count(item) > 1})
    if duplicate_fact_ids:
        raise AuditError(f"Fact IDs must be unique across desks: {duplicate_fact_ids}")

    standards_text = (edition / "desks" / "standards" / "memo.md").read_text(encoding="utf-8")
    first_line = next((line.strip() for line in standards_text.splitlines() if line.strip()), "")
    if first_line != "STATUS: APPROVED":
        raise AuditError("Standards and privacy memo is not approved")

    decisions = edition / "reports" / "editor-decisions.md"
    if not decisions.is_file() or "STATUS: PENDING" in decisions.read_text(encoding="utf-8"):
        raise AuditError("Managing editor decisions are incomplete")
    content_path = edition / "content.json"
    content = read_json(content_path)
    try:
        content_qa = generate.validate(content, output_html=root / "output" / "html" / "personal-daily.html")
    except ValueError as exc:
        raise AuditError(f"Content validation failed: {exc}") from exc
    token_report = read_json(edition / "reports" / "token-usage.json")
    token_meta = content.get("meta", {}).get("token_usage", {})
    if token_report.get("edition") != edition.name or any(
        token_report.get(key) != token_meta.get(key) for key in ("total_tokens", "status", "display")
    ):
        raise AuditError("Printed token usage does not match the reconciled edition report")
    content_ids: list[str] = []
    generate.collect_ids(content, content_ids)
    evidence_map = content.get("evidence_map")
    if not isinstance(evidence_map, dict):
        raise AuditError("content.json requires an evidence_map")
    missing_evidence = sorted(set(content_ids) - evidence_map.keys())
    extra_evidence = sorted(evidence_map.keys() - set(content_ids))
    if missing_evidence:
        raise AuditError(f"Content IDs missing evidence links: {missing_evidence}")
    if extra_evidence:
        raise AuditError(f"Evidence links reference unknown content IDs: {extra_evidence}")
    known_facts = set(all_fact_ids)
    for content_id, fact_ids in evidence_map.items():
        if not isinstance(fact_ids, list) or not fact_ids:
            raise AuditError(f"Evidence link must contain at least one fact ID: {content_id}")
        unknown = sorted(set(fact_ids) - known_facts)
        if unknown:
            raise AuditError(f"Evidence link for {content_id} references unknown facts: {unknown}")
    privacy_issues: list[PrivacyIssue] = []
    for path in edition.rglob("*"):
        if path.is_file() and path.name != "audit.json":
            privacy_issues.extend(scan_file(path))
    if privacy_issues:
        issue = privacy_issues[0]
        raise AuditError(f"Privacy lint failed at {issue.location}: {issue.kind}")

    report = {
        "status": "PASS",
        "edition": edition.name,
        "manifest_status": manifest["status"],
        "desks": desk_results,
        "content": content_qa,
        "evidence_links": len(evidence_map),
        "token_usage": {"total_tokens": token_report["total_tokens"], "status": token_report["status"]},
        "privacy_issues": [],
    }
    write_json(edition / "reports" / "audit.json", report)
    return report


def create_demo(root: Path) -> tuple[Path, dict[str, Any]]:
    import newsroom_board
    import token_usage

    edition_date = date(2026, 3, 2)
    fixture_now = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)
    edition = new_edition(root, edition_date, mode="demo", allow_example=True)
    fixture = root / "fixtures" / "synthetic-edition"
    for desk in DESKS:
        for name in ("memo.md", "snapshot.json"):
            shutil.copyfile(fixture / "desks" / desk / name, edition / "desks" / desk / name)
        snapshot_path = edition / "desks" / desk / "snapshot.json"
        snapshot = read_json(snapshot_path)
        snapshot["edition"] = edition.name
        write_json(snapshot_path, snapshot)
    shutil.copyfile(root / "content" / "sample-edition.json", edition / "content.json")
    shutil.copyfile(fixture / "editor-decisions.md", edition / "reports" / "editor-decisions.md")
    shutil.copyfile(fixture / "sources.md", edition / "sources.md")
    manifest = read_json(edition / "edition.json")
    manifest["status"] = "approved"
    manifest["desks"] = {
        desk: {"status": "complete", "cutoff": read_json(edition / "desks" / desk / "snapshot.json")["cutoff"]}
        for desk in DESKS
    }
    manifest["blind_spots"] = ["All reporting and identities are synthetic fixtures."]
    write_json(edition / "edition.json", manifest)

    discussion = newsroom_board.open_thread(
        root,
        edition,
        title="What should lead the sample edition?",
        topic="Choose the strongest useful lead without manufacturing urgency.",
        author="reader-service",
        opening="Lead with the weather shift. It changes the shape of the day and is supported by the freshest broadly useful evidence.",
        visibility="full",
        now=fixture_now,
    )
    newsroom_board.post_message(
        root,
        edition,
        discussion["slug"],
        author="privacy-restraint",
        kind="challenge",
        text="Keep the lead impersonal. The sample has no evidence that a private schedule item should be elevated merely to make the paper feel intimate.",
        reply_to="p0001",
        evidence_ids=["fact-sample-weather-shape", "fact-seven-day-personal-calendar"],
        now=fixture_now,
    )
    newsroom_board.post_message(
        root,
        edition,
        discussion["slug"],
        author="public-context",
        kind="response",
        text="The public briefs are useful but less immediate. They fit the rail, where readers can scan them without displacing the clearer service lead.",
        reply_to="p0001",
        evidence_ids=["fact-sample-public-briefs"],
        now=fixture_now,
    )
    newsroom_board.post_message(
        root,
        edition,
        discussion["slug"],
        author="production",
        kind="evidence",
        text="The forecast has enough hierarchy, numbers and forward motion to carry the broad lead while leaving the calendar visually legible.",
        reply_to="p0001",
        evidence_ids=["fact-sample-weather-shape"],
        now=fixture_now,
    )
    newsroom_board.close_thread(
        root,
        edition,
        discussion["slug"],
        decided_by="managing-editor",
        decision="Lead with the weather shift and keep personal schedule details in the service calendar.",
        rationale="It is the freshest high-confidence evidence with broad practical value, and the page plan supports it cleanly.",
        dissent_summary="Privacy and Restraint cautioned against using private details as artificial color; the decision adopts that restraint.",
        precedent=True,
        tags=["lead-selection", "restraint", "service"],
        revisit_when="A personal event has stronger verified consequence than the general service lead.",
        evidence_ids=["fact-sample-weather-shape", "fact-seven-day-personal-calendar"],
        now=fixture_now,
    )
    newsroom_output = newsroom_board.render_board(root, edition)

    synthetic_usage = [
        ("personal-reporter", 16500, "measured", "Synthetic runtime telemetry fixture."),
        ("money-opportunities-reporter", 9200, "estimated", "Synthetic role estimate fixture."),
        ("public-service-reporter", 14800, "measured", "Synthetic runtime telemetry fixture."),
        ("standards-privacy-editor", 11700, "measured", "Synthetic runtime telemetry fixture."),
        ("managing-editor", 27100, "estimated", "Synthetic editorial and deliberation estimate fixture."),
        ("art-production-editor", 7100, "measured", "Synthetic runtime telemetry fixture."),
    ]
    for role, total, status, basis in synthetic_usage:
        token_usage.record_usage(root, edition, role=role, total_tokens=total, status=status, basis=basis, now=fixture_now)
    token_usage.reconcile_usage(root, edition, now=fixture_now)

    report = audit_edition(root, edition)
    generate.generate(
        content_path=edition / "content.json",
        output_html=root / "output" / "html" / "personal-daily.html",
        content_qa_path=root / "output" / "qa" / "content.json",
    )
    manifest = read_json(edition / "edition.json")
    html_path = root / "output" / "html" / "personal-daily.html"
    manifest["status"] = "complete"
    manifest["release"] = {
        "html": str(html_path.relative_to(root)),
        "html_sha256": hashlib.sha256(html_path.read_bytes()).hexdigest(),
        "newsroom_html": str(newsroom_output.relative_to(root)) if newsroom_output else None,
    }
    write_json(edition / "edition.json", manifest)
    report = audit_edition(root, edition)
    return edition, report


def record_feedback(root: Path, edition: Path, category: str, text: str, scope: str) -> dict[str, Any]:
    record = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "edition": edition.name,
        "category": category,
        "scope": scope,
        "text": text,
    }
    issues = scan_value(record)
    if issues:
        raise AuditError(f"Privacy lint failed for reader feedback: {issues[0].kind}")
    feedback_dir = root / ".timely" / "feedback"
    feedback_dir.mkdir(parents=True, exist_ok=True)
    with (feedback_dir / "reader-feedback.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    report = edition / "reports" / "reader-feedback.md"
    with report.open("a", encoding="utf-8") as handle:
        if report.stat().st_size == 0:
            handle.write("# Reader feedback\n\n")
        handle.write(f"- {record['recorded_at']} | {category} | {scope} | {text}\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="timely", description="Personal Daily newsroom utilities")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create ignored private configuration from safe templates")
    init_parser.add_argument("--force", action="store_true", help="Overwrite existing private configuration")
    init_parser.add_argument("--interactive", action="store_true", help="Prompt for reader and source preferences")

    subparsers.add_parser("doctor", help="Inspect configuration, sources, and production dependencies")

    new_parser = subparsers.add_parser("new", help="Create a newsroom workspace for an edition")
    new_parser.add_argument("--date", default="today", help="Edition date in YYYY-MM-DD form")
    new_parser.add_argument("--mode", choices=("manual", "connected"), default="manual")

    subparsers.add_parser("demo", help="Create and audit a complete synthetic newsroom edition")

    audit_parser = subparsers.add_parser("audit", help="Audit a composed and standards-approved edition")
    audit_parser.add_argument("--edition", required=True, help="Edition slug or path")

    feedback_parser = subparsers.add_parser("feedback", help="Record private reader feedback without changing history")
    feedback_parser.add_argument("--edition", required=True)
    feedback_parser.add_argument("--category", required=True, choices=("edition", "preference", "privacy", "relationship", "source-authority"))
    feedback_parser.add_argument("--scope", choices=("edition", "durable"), default="edition")
    feedback_parser.add_argument("--text", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            created = init_workspace(ROOT, force=args.force)
            if args.interactive:
                interactive_customize(ROOT)
            print(json.dumps({"status": "CONFIG_CREATED", "created": [str(path.relative_to(ROOT)) for path in created], "next": "Review .timely/*.json, then run doctor."}, indent=2))
        elif args.command == "doctor":
            print(json.dumps(doctor(ROOT), indent=2))
        elif args.command == "new":
            edition = new_edition(ROOT, _parse_date(args.date), mode=args.mode)
            print(json.dumps({"status": "CREATED", "edition": edition.name, "path": str(edition.relative_to(ROOT)), "next": "Run the reporting desks defined in AGENTS.md."}, indent=2))
        elif args.command == "demo":
            edition, report = create_demo(ROOT)
            print(json.dumps({"status": "PASS", "edition": edition.name, "audit": report, "html": str(generate.OUTPUT_HTML.relative_to(ROOT))}, indent=2))
        elif args.command == "audit":
            edition = resolve_edition(ROOT, args.edition)
            print(json.dumps(audit_edition(ROOT, edition), indent=2))
        elif args.command == "feedback":
            edition = resolve_edition(ROOT, args.edition)
            print(json.dumps(record_feedback(ROOT, edition, args.category, args.text, args.scope), indent=2))
    except AuditError as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, indent=2), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
