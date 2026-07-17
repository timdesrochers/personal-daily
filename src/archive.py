#!/usr/bin/env python3
"""Compact, verify, index, search, and safely retire completed editions."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import newsroom_board
import timely
from privacy import scan_value


ROOT = Path(__file__).resolve().parents[1]


class ArchiveError(ValueError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ArchiveError(f"Missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ArchiveError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ArchiveError(f"Expected a JSON object in {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_policy(root: Path) -> dict[str, Any]:
    private = root / ".timely" / "retention.json"
    path = private if private.is_file() else root / "config" / "retention.example.json"
    policy = _read_json(path)
    if not policy.get("enabled", True):
        raise ArchiveError("Archival maintenance is disabled in .timely/retention.json")
    return policy


def _policy_root(root: Path, policy: dict[str, Any], key: str) -> Path:
    raw = policy.get(key)
    if not isinstance(raw, str) or not raw.strip() or Path(raw).is_absolute():
        raise ArchiveError(f"Retention setting {key} must be a relative path")
    resolved = (root / raw).resolve()
    if resolved == root.resolve() or root.resolve() not in resolved.parents:
        raise ArchiveError(f"Retention setting {key} escapes the project root")
    return resolved


def _resolve_edition(root: Path, value: str | Path) -> Path:
    direct = Path(value)
    edition = direct.resolve() if direct.is_dir() else (root / "editions" / str(value)).resolve()
    editions_root = (root / "editions").resolve()
    if not edition.is_dir() or editions_root not in edition.parents:
        raise ArchiveError(f"Edition not found under editions/: {value}")
    return edition


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(child.stat().st_size for child in path.rglob("*") if child.is_file())


def _relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _archive_destination(archive_root: Path, manifest: dict[str, Any]) -> Path:
    try:
        year, month, day = str(manifest["date"]).split("-")
    except (KeyError, ValueError) as exc:
        raise ArchiveError("Edition manifest requires an ISO date") from exc
    return archive_root / year / month / day / str(manifest["slug"])


def _copy(source: Path, destination: Path, *, required: bool = True) -> bool:
    if not source.is_file():
        if required:
            raise ArchiveError(f"Missing authoritative artifact: {source}")
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return True


def _selected_evidence(edition: Path, content: dict[str, Any]) -> dict[str, Any]:
    evidence_map = content.get("evidence_map")
    if not isinstance(evidence_map, dict):
        raise ArchiveError("Final content has no evidence map")
    selected_ids = {fact_id for fact_ids in evidence_map.values() for fact_id in fact_ids}
    available: dict[str, tuple[str, dict[str, Any]]] = {}
    desk_records: dict[str, dict[str, Any]] = {}
    for snapshot_path in sorted((edition / "desks").glob("*/snapshot.json")):
        snapshot = _read_json(snapshot_path)
        desk = str(snapshot.get("desk"))
        desk_records[desk] = {
            "cutoff": snapshot.get("cutoff"),
            "providers": snapshot.get("providers", []),
            "blind_spots": snapshot.get("blind_spots", []),
            "facts": [],
        }
        for fact in snapshot.get("facts", []):
            fact_id = fact.get("id")
            if fact_id in available:
                raise ArchiveError(f"Duplicate fact ID while archiving: {fact_id}")
            available[fact_id] = (desk, fact)
    unknown = sorted(selected_ids - available.keys())
    if unknown:
        raise ArchiveError(f"Content cites evidence absent from desk snapshots: {unknown}")
    for fact_id in sorted(selected_ids):
        desk, fact = available[fact_id]
        desk_records[desk]["facts"].append(fact)
    return {
        "schema_version": 1,
        "edition": edition.name,
        "selected_fact_ids": sorted(selected_ids),
        "evidence_map": evidence_map,
        "desks": desk_records,
    }


def _manifest_entries(stage: Path) -> list[dict[str, Any]]:
    entries = []
    for path in sorted(stage.rglob("*")):
        if path.is_file() and path.name != "archive-manifest.json":
            entries.append({"path": path.relative_to(stage).as_posix(), "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return entries


def verify_archive(path: Path) -> dict[str, Any]:
    manifest_path = path / "archive-manifest.json"
    manifest = _read_json(manifest_path)
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ArchiveError(f"Archive manifest has no file inventory: {manifest_path}")
    archive_root = path.resolve()
    for entry in entries:
        candidate = (archive_root / str(entry.get("path"))).resolve()
        if archive_root not in candidate.parents or not candidate.is_file():
            raise ArchiveError(f"Archived file is missing or unsafe: {entry.get('path')}")
        if candidate.stat().st_size != entry.get("bytes") or _sha256(candidate) != entry.get("sha256"):
            raise ArchiveError(f"Archived file failed verification: {entry.get('path')}")
    return {"status": "VERIFIED", "edition": manifest.get("edition"), "path": str(path), "files": len(entries)}


def resolve_archive(root: Path, value: str | Path) -> Path:
    policy = _load_policy(root)
    archive_root = _policy_root(root, policy, "archive_root")
    direct = Path(value)
    if direct.is_dir() and (direct / "archive-manifest.json").is_file():
        candidate = direct.resolve()
        if archive_root not in candidate.parents:
            raise ArchiveError(f"Archive is outside the configured archive root: {value}")
        return candidate
    matches = [path.parent for path in _archive_manifests(archive_root) if path.parent.name == str(value)]
    if len(matches) != 1:
        raise ArchiveError(f"Expected one archived edition named {value}; found {len(matches)}")
    return matches[0]


def show_history(root: Path, edition: str) -> dict[str, Any]:
    archived = resolve_archive(root, edition)
    return {
        "status": "ARCHIVED_EDITION",
        "manifest": _read_json(archived / "archive-manifest.json"),
        "edition": _read_json(archived / "edition.json"),
        "content": _read_json(archived / "content.json"),
        "evidence": _read_json(archived / "evidence.json"),
        "token_usage": _read_json(archived / "token-usage.json"),
        "editor_decisions": (archived / "editor-decisions.md").read_text(encoding="utf-8"),
        "newsroom_digest": (archived / "newsroom.md").read_text(encoding="utf-8"),
    }


def archive_edition(root: Path, edition: Path) -> dict[str, Any]:
    edition = _resolve_edition(root, edition)
    policy = _load_policy(root)
    manifest = _read_json(edition / "edition.json")
    if manifest.get("slug") != edition.name:
        raise ArchiveError("Edition slug does not match its workspace")
    if manifest.get("status") not in policy.get("archive_statuses", ["complete"]):
        raise ArchiveError(f"Edition status is not archival: {manifest.get('status')}")
    try:
        audit = timely.audit_edition(root, edition)
    except timely.AuditError as exc:
        raise ArchiveError(f"Only a currently passing edition may be archived: {exc}") from exc
    standards = edition / "desks" / "standards" / "memo.md"
    if not standards.is_file() or next((line.strip() for line in standards.read_text(encoding="utf-8").splitlines() if line.strip()), "") != "STATUS: APPROVED":
        raise ArchiveError("Only a standards-approved edition may be archived")

    archive_root = _policy_root(root, policy, "archive_root")
    destination = _archive_destination(archive_root, manifest)
    if destination.is_dir():
        archived_manifest = _read_json(destination / "archive-manifest.json")
        archived_content_hash = next(
            (entry.get("sha256") for entry in archived_manifest.get("files", []) if entry.get("path") == "content.json"),
            None,
        )
        if archived_content_hash != _sha256(edition / "content.json"):
            raise ArchiveError("An immutable archive already exists with different final content; create a revision or correction record")
        verified = verify_archive(destination)
        rebuild_index(root)
        return {**verified, "status": "ALREADY_ARCHIVED", "already_archived": True}
    archive_root.mkdir(parents=True, exist_ok=True)
    staging_root = archive_root / ".staging"
    staging_root.mkdir(exist_ok=True)
    stage = staging_root / uuid.uuid4().hex
    stage.mkdir()
    try:
        content = _read_json(edition / "content.json")
        release = manifest.get("release", {})
        expected_content_hash = release.get("content_sha256")
        if expected_content_hash and expected_content_hash != _sha256(edition / "content.json"):
            raise ArchiveError("Final content no longer matches its recorded release hash")
        evidence = _selected_evidence(edition, content)
        _write_json(stage / "edition.json", manifest)
        _write_json(stage / "content.json", content)
        _write_json(stage / "evidence.json", evidence)
        _copy(edition / "sources.md", stage / "sources.md")
        _copy(edition / "reports" / "editor-decisions.md", stage / "editor-decisions.md")
        _copy(standards, stage / "standards-approval.md")
        _copy(edition / "reports" / "audit.json", stage / "audit.json")
        _copy(edition / "reports" / "token-usage.json", stage / "token-usage.json")
        _copy(edition / "reports" / "corrections.md", stage / "corrections.md", required=False)
        _copy(edition / "reports" / "reader-feedback.md", stage / "reader-feedback.md", required=False)

        (stage / "newsroom.md").write_text(newsroom_board.digest_board(edition), encoding="utf-8")
        if policy.get("keep_full_thread_transcripts", True):
            for source in sorted((edition / "board").glob("*.jsonl")) if (edition / "board").is_dir() else []:
                threads = stage / "threads"
                threads.mkdir(exist_ok=True)
                if policy.get("compress_thread_transcripts", True):
                    with source.open("rb") as input_handle, gzip.GzipFile(filename=str(threads / f"{source.name}.gz"), mode="wb", mtime=0) as output_handle:
                        shutil.copyfileobj(input_handle, output_handle)
                else:
                    shutil.copy2(source, threads / source.name)

        proof_value = manifest.get("release", {}).get("canonical_proof")
        if policy.get("keep_canonical_proof", True) and isinstance(proof_value, str):
            proof = (root / proof_value).resolve()
            if root.resolve() not in proof.parents or proof.suffix.casefold() != ".pdf":
                raise ArchiveError("Canonical proof path is outside the project or not a PDF")
            expected_proof_hash = manifest.get("release", {}).get("canonical_proof_sha256")
            if expected_proof_hash and expected_proof_hash != _sha256(proof):
                raise ArchiveError("Canonical proof no longer matches its recorded release hash")
            _copy(proof, stage / "canonical-proof.pdf")

        issues = scan_value({"manifest": manifest, "content": content, "evidence": evidence})
        if issues:
            raise ArchiveError(f"Privacy lint failed during archive compaction: {issues[0].kind}")
        entries = _manifest_entries(stage)
        archive_manifest = {
            "schema_version": 1,
            "edition": edition.name,
            "date": manifest["date"],
            "title": content.get("meta", {}).get("title", edition.name),
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "source_status": manifest["status"],
            "retention_policy_version": policy.get("schema_version", 1),
            "selected_fact_count": len(evidence["selected_fact_ids"]),
            "evidence_link_count": len(evidence["evidence_map"]),
            "token_usage": _read_json(stage / "token-usage.json").get("total_tokens"),
            "files": entries,
        }
        _write_json(stage / "archive-manifest.json", archive_manifest)
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(stage, destination)
    except Exception:
        if stage.exists():
            shutil.rmtree(stage)
        raise
    verified = verify_archive(destination)
    rebuild_index(root)
    return {**verified, "status": "ARCHIVED", "selected_fact_count": archive_manifest["selected_fact_count"], "bytes": _safe_size(destination)}


def archive_all_completed(root: Path) -> dict[str, Any]:
    policy = _load_policy(root)
    results = []
    errors = []
    for edition in sorted((root / "editions").glob("*")):
        if not edition.is_dir() or not (edition / "edition.json").is_file():
            continue
        try:
            manifest = _read_json(edition / "edition.json")
            if manifest.get("status") not in policy.get("archive_statuses", ["complete"]):
                continue
            results.append(archive_edition(root, edition))
        except (ArchiveError, timely.AuditError) as exc:
            errors.append({"edition": edition.name, "detail": str(exc)})
    return {"status": "PASS" if not errors else "PARTIAL", "archived": results, "errors": errors}


def _archive_manifests(archive_root: Path) -> Iterable[Path]:
    if not archive_root.is_dir():
        return []
    return sorted(path for path in archive_root.rglob("archive-manifest.json") if ".staging" not in path.parts)


def _searchable_text(archive: Path) -> str:
    parts = []
    for name in ("content.json", "evidence.json", "editor-decisions.md", "sources.md", "standards-approval.md", "newsroom.md", "corrections.md"):
        path = archive / name
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def rebuild_index(root: Path) -> dict[str, Any]:
    policy = _load_policy(root)
    archive_root = _policy_root(root, policy, "archive_root")
    index_path = root / ".timely" / "archive-index.sqlite3"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = index_path.with_name(f".{index_path.name}.{uuid.uuid4().hex}.tmp")
    count = 0
    try:
        connection = sqlite3.connect(temp_path)
        connection.execute(
            "CREATE TABLE editions (slug TEXT PRIMARY KEY, edition_date TEXT NOT NULL, title TEXT NOT NULL, path TEXT NOT NULL, archived_at TEXT NOT NULL, content_sha256 TEXT NOT NULL, token_usage INTEGER, search_text TEXT NOT NULL)"
        )
        connection.execute("CREATE INDEX editions_date_idx ON editions(edition_date DESC)")
        for manifest_path in _archive_manifests(archive_root):
            manifest = _read_json(manifest_path)
            archive = manifest_path.parent
            content_hash = next((entry["sha256"] for entry in manifest.get("files", []) if entry.get("path") == "content.json"), "")
            connection.execute(
                "INSERT INTO editions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    manifest["edition"],
                    manifest["date"],
                    manifest.get("title", manifest["edition"]),
                    _relative(root, archive),
                    manifest["archived_at"],
                    content_hash,
                    manifest.get("token_usage"),
                    _searchable_text(archive),
                ),
            )
            count += 1
        connection.commit()
        connection.close()
        os.replace(temp_path, index_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return {"status": "INDEXED", "editions": count, "index": _relative(root, index_path)}


def search_history(root: Path, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    query = query.strip()
    if not query:
        raise ArchiveError("History search requires a nonempty query")
    index_path = root / ".timely" / "archive-index.sqlite3"
    if not index_path.is_file():
        rebuild_index(root)
    connection = sqlite3.connect(index_path)
    rows = connection.execute(
        "SELECT slug, edition_date, title, path, token_usage, search_text FROM editions WHERE search_text LIKE ? ORDER BY edition_date DESC, slug DESC LIMIT ?",
        (f"%{query}%", max(1, min(limit, 100))),
    ).fetchall()
    connection.close()
    results = []
    needle = query.casefold()
    for slug, edition_date, title, path, token_usage, text in rows:
        folded = text.casefold()
        offset = folded.find(needle)
        start = max(0, offset - 80)
        end = min(len(text), offset + len(query) + 120)
        snippet = " ".join(text[start:end].split())
        results.append({"edition": slug, "date": edition_date, "title": title, "path": path, "token_usage": token_usage, "snippet": snippet})
    return results


def _edition_age(manifest: dict[str, Any], now: datetime) -> timedelta:
    value = manifest.get("data_cutoff") or f"{manifest.get('date')}T00:00:00+00:00"
    try:
        observed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ArchiveError(f"Invalid edition cutoff: {value}") from exc
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc) - observed.astimezone(timezone.utc)


def maintenance_plan(root: Path, *, now: datetime | None = None) -> dict[str, Any]:
    policy = _load_policy(root)
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    archive_root = _policy_root(root, policy, "archive_root")
    trash_root = _policy_root(root, policy, "trash_root")
    candidates: list[tuple[Path, dict[str, Any], timedelta]] = []
    abandoned_actions = []
    skipped = []
    abandoned_age = timedelta(days=int(policy.get("abandoned_workspace_days", 30)))
    for edition in sorted((root / "editions").glob("*")):
        if not edition.is_dir() or not (edition / "edition.json").is_file():
            continue
        try:
            manifest = _read_json(edition / "edition.json")
            age = _edition_age(manifest, current)
        except ArchiveError as exc:
            skipped.append({"path": _relative(root, edition), "reason": str(exc), "requires_manual_review": True})
            continue
        if manifest.get("status") in policy.get("archive_statuses", ["complete"]):
            candidates.append((edition, manifest, age))
        else:
            if age > abandoned_age:
                abandoned_actions.append(
                    {
                        "kind": "trash_abandoned_workspace",
                        "path": _relative(root, edition),
                        "edition": edition.name,
                        "reason": f"unreleased workspace inactive for more than {abandoned_age.days} days; no archive will be created",
                        "bytes": _safe_size(edition),
                    }
                )
    candidates.sort(key=lambda item: (item[1].get("data_cutoff", ""), item[0].name), reverse=True)
    actions = abandoned_actions
    keep_count = int(policy.get("max_active_editions", 21))
    keep_age = timedelta(days=int(policy.get("active_workspace_days", 7)))
    for index, (edition, manifest, age) in enumerate(candidates):
        reasons = []
        if age > keep_age:
            reasons.append(f"older than {keep_age.days} active-workspace days")
        if index >= keep_count:
            reasons.append(f"beyond newest {keep_count} completed editions")
        if not reasons:
            continue
        destination = _archive_destination(archive_root, manifest)
        actions.append(
            {
                "kind": "trash_workspace" if destination.is_dir() else "archive_then_trash",
                "path": _relative(root, edition),
                "edition": edition.name,
                "reason": "; ".join(reasons),
                "bytes": _safe_size(edition),
            }
        )
    temp_cutoff = current - timedelta(hours=int(policy.get("temporary_file_hours", 24)))
    temp_root = root / "tmp"
    if temp_root.is_dir():
        for path in sorted(temp_root.iterdir()):
            modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            if modified < temp_cutoff:
                actions.append({"kind": "trash_temp", "path": _relative(root, path), "reason": "expired temporary artifact", "bytes": _safe_size(path)})
    staging_root = archive_root / ".staging"
    if staging_root.is_dir():
        for path in sorted(staging_root.iterdir()):
            modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            if modified < temp_cutoff:
                actions.append({"kind": "trash_archive_staging", "path": _relative(root, path), "reason": "expired interrupted archive staging", "bytes": _safe_size(path)})
    vacuum_candidates = []
    trash_cutoff = current - timedelta(days=int(policy.get("trash_grace_days", 14)))
    if trash_root.is_dir():
        for batch in sorted(trash_root.iterdir()):
            if not batch.is_dir():
                continue
            modified = datetime.fromtimestamp(batch.stat().st_mtime, tz=timezone.utc)
            if modified < trash_cutoff:
                vacuum_candidates.append({"path": _relative(root, batch), "bytes": _safe_size(batch), "eligible": bool(policy.get("allow_permanent_delete", False))})
    return {
        "status": "PLAN",
        "generated_at": current.isoformat(),
        "actions": actions,
        "action_bytes": sum(item["bytes"] for item in actions),
        "vacuum_candidates": vacuum_candidates,
        "permanent_delete_enabled": bool(policy.get("allow_permanent_delete", False)),
        "skipped": skipped,
    }


def apply_maintenance(root: Path, *, yes: bool, now: datetime | None = None) -> dict[str, Any]:
    if not yes:
        raise ArchiveError("Maintenance apply requires --yes")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    policy = _load_policy(root)
    trash_root = _policy_root(root, policy, "trash_root")
    plan = maintenance_plan(root, now=current)
    batch = trash_root / current.strftime("%Y%m%dT%H%M%SZ")
    if batch.exists():
        batch = trash_root / f"{current.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    applied = []
    for action in plan["actions"]:
        source = (root / action["path"]).resolve()
        if root.resolve() not in source.parents or not source.exists():
            raise ArchiveError(f"Maintenance target is missing or unsafe: {action['path']}")
        if action["kind"] in {"archive_then_trash", "trash_workspace", "trash_abandoned_workspace"}:
            edition = source
            if action["kind"] == "archive_then_trash":
                archive_edition(root, edition)
            elif action["kind"] == "trash_workspace":
                manifest = _read_json(edition / "edition.json")
                verify_archive(_archive_destination(_policy_root(root, policy, "archive_root"), manifest))
            destination = batch / "editions" / edition.name
        elif action["kind"] == "trash_archive_staging":
            destination = batch / "archive-staging" / source.name
        else:
            destination = batch / "tmp" / source.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise ArchiveError(f"Trash destination already exists: {destination}")
        shutil.move(str(source), str(destination))
        applied.append({**action, "trash_path": _relative(root, destination)})
    return {"status": "APPLIED", "applied": applied, "recoverable_until_days": int(policy.get("trash_grace_days", 14)), "trash_batch": _relative(root, batch) if applied else None}


def vacuum_trash(root: Path, *, yes: bool, now: datetime | None = None) -> dict[str, Any]:
    if not yes:
        raise ArchiveError("Vacuum requires --yes")
    policy = _load_policy(root)
    if not policy.get("allow_permanent_delete", False):
        raise ArchiveError("Permanent deletion is disabled; set allow_permanent_delete only after reviewing a maintenance plan")
    trash_root = _policy_root(root, policy, "trash_root")
    plan = maintenance_plan(root, now=now)
    removed = []
    for candidate in plan["vacuum_candidates"]:
        path = (root / candidate["path"]).resolve()
        if trash_root not in path.parents or not path.is_dir():
            raise ArchiveError(f"Vacuum target is unsafe: {candidate['path']}")
        shutil.rmtree(path)
        removed.append(candidate)
    return {"status": "VACUUMED", "removed": removed, "bytes": sum(item["bytes"] for item in removed)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Personal Daily archival and retention utilities")
    subparsers = parser.add_subparsers(dest="command", required=True)
    archive_parser = subparsers.add_parser("archive", help="Create a compact immutable archive")
    archive_parser.add_argument("--edition", required=True)
    subparsers.add_parser("archive-all", help="Archive every currently completed edition")
    verify_parser = subparsers.add_parser("verify", help="Verify an edition's archive hashes")
    verify_parser.add_argument("--edition", required=True)
    show_parser = subparsers.add_parser("show", help="Return an authoritative archived edition record")
    show_parser.add_argument("--edition", required=True)
    subparsers.add_parser("rebuild-index", help="Rebuild the disposable history index")
    search_parser = subparsers.add_parser("search", help="Search archived editorial history")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=10)
    subparsers.add_parser("plan", help="Show archival and cleanup actions without changing files")
    apply_parser = subparsers.add_parser("apply", help="Archive, verify, then move expired workspaces to recoverable trash")
    apply_parser.add_argument("--yes", action="store_true")
    vacuum_parser = subparsers.add_parser("vacuum", help="Permanently delete eligible trash when policy permits")
    vacuum_parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "archive":
            result: Any = archive_edition(ROOT, _resolve_edition(ROOT, args.edition))
        elif args.command == "archive-all":
            result = archive_all_completed(ROOT)
        elif args.command == "verify":
            result = verify_archive(resolve_archive(ROOT, args.edition))
        elif args.command == "show":
            result = show_history(ROOT, args.edition)
        elif args.command == "rebuild-index":
            result = rebuild_index(ROOT)
        elif args.command == "search":
            result = {"status": "RESULTS", "query": args.query, "results": search_history(ROOT, args.query, limit=args.limit)}
        elif args.command == "plan":
            result = maintenance_plan(ROOT)
        elif args.command == "apply":
            result = apply_maintenance(ROOT, yes=args.yes)
        else:
            result = vacuum_trash(ROOT, yes=args.yes)
        print(json.dumps(result, indent=2))
        if isinstance(result, dict) and result.get("status") == "PARTIAL":
            return 3
    except (ArchiveError, newsroom_board.BoardError) as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, indent=2), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
