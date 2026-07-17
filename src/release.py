#!/usr/bin/env python3
"""Attach verified production artifacts to an edition manifest before archiving."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import timely


ROOT = Path(__file__).resolve().parents[1]


class ReleaseError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ReleaseError(f"Production artifact is outside the project root: {path}") from exc


def finalize_release(
    root: Path,
    *,
    content: Path,
    html: Path,
    proof: Path,
    press: Path,
    qa: Path,
) -> dict[str, Any]:
    content = content.resolve()
    edition = content.parent
    if not (edition / "edition.json").is_file():
        return {"status": "SAMPLE_BUILD", "detail": "Content is not inside an edition workspace; no release manifest changed."}
    editions_root = (root / "editions").resolve()
    if editions_root not in edition.parents or content.name != "content.json":
        raise ReleaseError("Edition content must be editions/<slug>/content.json")
    for path in (html, proof, press, qa):
        if not path.is_file():
            raise ReleaseError(f"Missing production artifact: {path}")
    timely.audit_edition(root, edition)

    canonical = edition / "production" / "canonical-proof.pdf"
    canonical.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(proof, canonical)
    manifest = timely.read_json(edition / "edition.json")
    manifest["status"] = "complete"
    manifest["release"] = {
        "finalized_at": datetime.now(timezone.utc).isoformat(),
        "content_sha256": _sha256(content),
        "html": _relative(root, html),
        "html_sha256": _sha256(html),
        "canonical_proof": _relative(root, canonical),
        "canonical_proof_sha256": _sha256(canonical),
        "press_pdf": _relative(root, press),
        "press_pdf_sha256": _sha256(press),
        "qa": _relative(root, qa),
        "qa_sha256": _sha256(qa),
    }
    timely.write_json(edition / "edition.json", manifest)
    audit = timely.audit_edition(root, edition)
    return {"status": "COMPLETE", "edition": edition.name, "release": manifest["release"], "audit": audit}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Finalize a produced Personal Daily edition")
    parser.add_argument("--content", type=Path, required=True)
    parser.add_argument("--html", type=Path, required=True)
    parser.add_argument("--proof", type=Path, required=True)
    parser.add_argument("--press", type=Path, required=True)
    parser.add_argument("--qa", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = finalize_release(ROOT, content=args.content, html=args.html, proof=args.proof, press=args.press, qa=args.qa)
        print(json.dumps(result, indent=2))
    except (ReleaseError, timely.AuditError) as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, indent=2), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
