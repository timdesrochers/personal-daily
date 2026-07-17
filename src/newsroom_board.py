#!/usr/bin/env python3
"""Append-only editorial discussion threads with durable decisions and digests."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from privacy import scan_value


ROOT = Path(__file__).resolve().parents[1]
POST_KINDS = {"proposal", "evidence", "question", "challenge", "response", "dissent", "system"}
SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class BoardError(ValueError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BoardError(f"Missing required file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise BoardError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise BoardError(f"Expected a JSON object in {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _configuration(root: Path) -> dict[str, Any]:
    private = root / ".timely" / "newsroom.json"
    path = private if private.is_file() else root / "config" / "newsroom.example.json"
    config = _read_json(path)
    if not config.get("enabled", True):
        raise BoardError("The newsroom board is disabled in .timely/newsroom.json")
    return config


def resolve_edition(root: Path, value: str | Path) -> Path:
    direct = Path(value)
    if direct.is_dir():
        edition = direct.resolve()
    else:
        edition = (root / "editions" / str(value)).resolve()
    editions_root = (root / "editions").resolve()
    if not edition.is_dir() or editions_root not in edition.parents:
        raise BoardError(f"Edition not found under editions/: {value}")
    return edition


def _board_dir(edition: Path) -> Path:
    path = edition / "board"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    if not slug:
        raise BoardError("A thread title must contain letters or numbers")
    return slug[:72].rstrip("-")


def _thread_paths(edition: Path, slug: str) -> tuple[Path, Path, Path]:
    if not SLUG_PATTERN.fullmatch(slug):
        raise BoardError(f"Invalid thread slug: {slug}")
    board = _board_dir(edition)
    return board / f"{slug}.meta.json", board / f"{slug}.jsonl", board / f"{slug}.summary.md"


def _factions(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    configured = config.get("factions", {})
    if isinstance(configured, dict):
        return {key: value for key, value in configured.items() if isinstance(key, str) and isinstance(value, dict)}
    result: dict[str, dict[str, Any]] = {}
    if isinstance(configured, list):
        for faction in configured:
            if isinstance(faction, dict) and isinstance(faction.get("id"), str):
                result[faction["id"]] = faction
    return result


def _check_author(config: dict[str, Any], author: str) -> None:
    if author not in _factions(config):
        raise BoardError(f"Unknown editorial faction: {author}")


def _check_reduced(value: Any, location: str) -> None:
    issues = scan_value(value)
    if issues:
        issue = issues[0]
        raise BoardError(f"Privacy lint failed for {location} at {issue.location}: {issue.kind}")


def _read_posts(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    posts: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            post = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BoardError(f"Invalid post JSON at {path}:{line_number}: {exc}") from exc
        if not isinstance(post, dict):
            raise BoardError(f"Expected an object at {path}:{line_number}")
        posts.append(post)
    return posts


def _append_post(
    root: Path,
    edition: Path,
    slug: str,
    *,
    author: str,
    kind: str,
    text: str,
    reply_to: str | None = None,
    evidence_ids: list[str] | None = None,
    now: datetime | None = None,
    allow_decision: bool = False,
) -> dict[str, Any]:
    config = _configuration(root)
    _check_author(config, author)
    allowed = POST_KINDS | ({"decision"} if allow_decision else set())
    if kind not in allowed:
        raise BoardError(f"Unsupported post kind: {kind}")
    text = text.strip()
    if not text:
        raise BoardError("A newsroom post cannot be empty")
    evidence_ids = evidence_ids or []
    if any(not isinstance(item, str) or not SLUG_PATTERN.fullmatch(item) for item in evidence_ids):
        raise BoardError("Evidence IDs must use lowercase dash-separated identifiers")

    meta_path, posts_path, _ = _thread_paths(edition, slug)
    meta = _read_json(meta_path)
    if meta.get("state") != "open":
        raise BoardError(f"Thread is closed: {slug}")
    posts = _read_posts(posts_path)
    known_ids = {post.get("id") for post in posts}
    if reply_to is not None and reply_to not in known_ids:
        raise BoardError(f"Reply target does not exist in {slug}: {reply_to}")
    post = {
        "schema_version": 1,
        "id": f"p{len(posts) + 1:04d}",
        "thread": slug,
        "edition": edition.name,
        "posted_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
        "author": author,
        "kind": kind,
        "reply_to": reply_to,
        "text": text,
        "evidence_ids": evidence_ids,
    }
    _check_reduced(post, f"thread {slug}")
    with posts_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(post, ensure_ascii=False) + "\n")
    return post


def open_thread(
    root: Path,
    edition: Path,
    *,
    title: str,
    topic: str,
    author: str,
    opening: str | None = None,
    visibility: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    edition = resolve_edition(root, edition)
    config = _configuration(root)
    _check_author(config, author)
    selected_visibility = visibility or config.get("visibility", "summary")
    if selected_visibility not in {"private", "summary", "full"}:
        raise BoardError(f"Unsupported visibility: {selected_visibility}")
    base_slug = _slugify(title)
    slug = base_slug
    index = 2
    while _thread_paths(edition, slug)[0].exists():
        slug = f"{base_slug}-{index}"
        index += 1
    timestamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    meta = {
        "schema_version": 1,
        "slug": slug,
        "edition": edition.name,
        "title": title.strip(),
        "topic": topic.strip(),
        "state": "open",
        "created_at": timestamp,
        "created_by": author,
        "visibility": selected_visibility,
        "closed_at": None,
        "decision": None,
        "rationale": None,
        "dissent_summary": None,
        "precedent": False,
        "tags": [],
        "revisit_when": None,
    }
    if not meta["title"] or not meta["topic"]:
        raise BoardError("Thread title and topic are required")
    _check_reduced(meta, f"thread {slug}")
    if opening:
        _check_reduced({"text": opening}, f"thread {slug} opening")
    meta_path, posts_path, _ = _thread_paths(edition, slug)
    _write_json(meta_path, meta)
    posts_path.touch(exist_ok=False)
    if opening:
        _append_post(root, edition, slug, author=author, kind="proposal", text=opening, now=now)
    return meta


def post_message(
    root: Path,
    edition: Path,
    slug: str,
    *,
    author: str,
    kind: str,
    text: str,
    reply_to: str | None = None,
    evidence_ids: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    return _append_post(
        root,
        resolve_edition(root, edition),
        slug,
        author=author,
        kind=kind,
        text=text,
        reply_to=reply_to,
        evidence_ids=evidence_ids,
        now=now,
    )


def _thread_summary(meta: dict[str, Any], posts: list[dict[str, Any]]) -> str:
    decision = meta.get("decision") or "Pending"
    rationale = meta.get("rationale") or "No final rationale recorded."
    dissent = meta.get("dissent_summary") or "No dissent summary recorded."
    tags = ", ".join(meta.get("tags", [])) or "none"
    return (
        f"# {meta['title']}\n\n"
        f"- Thread: `{meta['slug']}`\n"
        f"- Edition: `{meta['edition']}`\n"
        f"- State: {meta['state']}\n"
        f"- Visibility: {meta['visibility']}\n"
        f"- Posts: {len(posts)}\n"
        f"- Precedent: {'yes' if meta.get('precedent') else 'no'}\n"
        f"- Tags: {tags}\n\n"
        f"## Decision\n\n{decision}\n\n"
        f"## Rationale\n\n{rationale}\n\n"
        f"## Dissent preserved\n\n{dissent}\n"
    )


def close_thread(
    root: Path,
    edition: Path,
    slug: str,
    *,
    decided_by: str,
    decision: str,
    rationale: str,
    dissent_summary: str,
    precedent: bool = False,
    tags: list[str] | None = None,
    revisit_when: str | None = None,
    evidence_ids: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    edition = resolve_edition(root, edition)
    config = _configuration(root)
    authority = config.get("decision_authority", "managing-editor")
    if decided_by != authority:
        raise BoardError(f"Only the configured decision authority may close a thread: {authority}")
    if config.get("require_dissent_summary", True) and not dissent_summary.strip():
        raise BoardError("A dissent summary is required, even when no unresolved dissent remains")
    tags = tags or []
    if any(not SLUG_PATTERN.fullmatch(tag) for tag in tags):
        raise BoardError("Tags must use lowercase dash-separated identifiers")
    _check_reduced(
        {
            "decision": decision,
            "rationale": rationale,
            "dissent_summary": dissent_summary,
            "revisit_when": revisit_when,
            "tags": tags,
        },
        f"thread {slug} closing record",
    )
    decision_post = _append_post(
        root,
        edition,
        slug,
        author=decided_by,
        kind="decision",
        text=f"{decision.strip()}\n\nRationale: {rationale.strip()}\n\nDissent: {dissent_summary.strip()}",
        evidence_ids=evidence_ids,
        now=now,
        allow_decision=True,
    )
    meta_path, posts_path, summary_path = _thread_paths(edition, slug)
    meta = _read_json(meta_path)
    meta.update(
        {
            "state": "closed",
            "closed_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
            "decided_by": decided_by,
            "decision_post": decision_post["id"],
            "decision": decision.strip(),
            "rationale": rationale.strip(),
            "dissent_summary": dissent_summary.strip(),
            "precedent": bool(precedent),
            "tags": tags,
            "revisit_when": revisit_when.strip() if revisit_when else None,
        }
    )
    _check_reduced(meta, f"thread {slug} decision")
    _write_json(meta_path, meta)
    summary_path.write_text(_thread_summary(meta, _read_posts(posts_path)), encoding="utf-8")
    return meta


def _all_threads(edition: Path) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    board = edition / "board"
    if not board.is_dir():
        return []
    result = []
    for meta_path in sorted(board.glob("*.meta.json")):
        meta = _read_json(meta_path)
        _, posts_path, _ = _thread_paths(edition, meta["slug"])
        result.append((meta, _read_posts(posts_path)))
    return result


def digest_board(edition: Path) -> str:
    threads = _all_threads(edition)
    lines = [f"# Newsroom digest: {edition.name}", ""]
    if not threads:
        lines.extend(["No newsroom deliberations were recorded for this edition.", ""])
        return "\n".join(lines)
    for meta, posts in threads:
        lines.extend(
            [
                f"## {meta['title']}",
                "",
                f"- Topic: {meta['topic']}",
                f"- State: {meta['state']}",
                f"- Contributions: {len(posts)}",
                f"- Decision: {meta.get('decision') or 'Pending'}",
                f"- Rationale: {meta.get('rationale') or 'Pending'}",
                f"- Dissent: {meta.get('dissent_summary') or 'Pending'}",
                f"- Precedent: {'yes' if meta.get('precedent') else 'no'}",
                f"- Tags: {', '.join(meta.get('tags', [])) or 'none'}",
                "",
            ]
        )
    return "\n".join(lines)


def render_board(root: Path, edition: Path, output_path: Path | None = None) -> Path | None:
    edition = resolve_edition(root, edition)
    config = _configuration(root)
    threads = _all_threads(edition)
    output = output_path or root / "output" / "newsroom" / edition.name / "index.html"
    if not config.get("render_html", True) or (threads and all(meta.get("visibility") == "private" for meta, _ in threads)):
        if output.is_file():
            output.unlink()
        return None
    factions = _factions(config)
    thread_markup: list[str] = []
    for meta, posts in threads:
        visibility = meta.get("visibility", "summary")
        if visibility == "private":
            continue
        state_class = "closed" if meta.get("state") == "closed" else "open"
        post_markup: list[str] = []
        if visibility == "full":
            for post in posts:
                faction = factions.get(post.get("author"), {})
                label = faction.get("label", post.get("author", "Unknown"))
                reply = f" · in reply to {html.escape(post['reply_to'])}" if post.get("reply_to") else ""
                evidence = ", ".join(post.get("evidence_ids", []))
                evidence_markup = f'<div class="evidence">Evidence: {html.escape(evidence)}</div>' if evidence else ""
                paragraphs = "".join(f"<p>{html.escape(part)}</p>" for part in post.get("text", "").split("\n\n"))
                post_markup.append(
                    f'<article class="post"><div class="posthead"><strong>{html.escape(str(label))}</strong>'
                    f' · {html.escape(str(post.get("kind", "post")))} · {html.escape(str(post.get("id", "")))}{reply}</div>'
                    f'<div class="postbody">{paragraphs}{evidence_markup}</div></article>'
                )
        else:
            post_markup.append('<p class="summary-note">Conversation hidden; the closing record is shown.</p>')
        decision_markup = ""
        if meta.get("state") == "closed":
            decision_markup = (
                '<section class="decision"><h3>Decision</h3>'
                f'<p>{html.escape(str(meta.get("decision") or ""))}</p>'
                '<h3>Rationale</h3>'
                f'<p>{html.escape(str(meta.get("rationale") or ""))}</p>'
                '<h3>Dissent preserved</h3>'
                f'<p>{html.escape(str(meta.get("dissent_summary") or ""))}</p></section>'
            )
        thread_markup.append(
            f'<section class="thread"><div class="thread-title"><span class="state {state_class}">{state_class}</span>'
            f'<h2>{html.escape(str(meta["title"]))}</h2><p>{html.escape(str(meta["topic"]))}</p></div>'
            f'{"".join(post_markup)}{decision_markup}</section>'
        )
    empty = '<section class="thread"><p>No public newsroom threads for this edition.</p></section>' if not thread_markup else ""
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="icon" href="data:,">
<title>Newsroom — {html.escape(edition.name)}</title>
<style>
:root{{--ink:#18150f;--paper:#efe7d1;--panel:#fffaf0;--rule:#82775f;--link:#153b67;--open:#6d5310;--closed:#28553a}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.45 Georgia,serif}}
header,main,footer{{width:min(900px,calc(100% - 28px));margin:auto}} header{{padding:36px 0 18px;border-bottom:4px double var(--ink)}}
.eyebrow,.posthead,.state,footer{{font:12px/1.2 ui-monospace,SFMono-Regular,Menlo,monospace;text-transform:uppercase;letter-spacing:.06em}}
h1{{margin:.15em 0 0;font-size:clamp(34px,7vw,64px);line-height:1}} header p{{max-width:65ch}}
.thread{{margin:22px 0;border:1px solid var(--rule);background:var(--panel);box-shadow:4px 4px 0 #c7bda5}}
.thread-title{{padding:16px 18px;border-bottom:1px solid var(--rule)}} h2{{margin:.25em 0 0;font-size:25px}} .thread-title p{{margin:.4em 0 0}}
.state{{float:right;border:1px solid currentColor;padding:4px 7px}} .state.open{{color:var(--open)}} .state.closed{{color:var(--closed)}}
.post{{border-bottom:1px dotted var(--rule)}} .posthead{{padding:8px 14px;background:#ddd2b8;color:#413927}}
.postbody{{padding:11px 18px 13px}} .postbody p{{margin:.35em 0}} .evidence{{margin-top:9px;color:var(--link);font:12px ui-monospace,monospace}}
.decision{{margin:14px;border:3px double var(--ink);padding:12px 16px;background:#f6efd9}} .decision h3{{margin:.5em 0 .1em;font:700 13px ui-monospace,monospace;text-transform:uppercase}}
.decision p{{margin:.2em 0 .8em}} .summary-note{{padding:0 18px;color:#645b49;font-style:italic}} footer{{padding:18px 0 35px;border-top:1px solid var(--rule)}}
</style></head><body><header><div class="eyebrow">Personal Daily · Editorial bulletin board</div><h1>The Newsroom</h1>
<p>Arguments are append-only. Decisions preserve their rationale, evidence references, and dissent so editorial judgment can improve without rewriting history.</p>
<div class="eyebrow">Edition {html.escape(edition.name)}</div></header><main>{"".join(thread_markup)}{empty}</main>
<footer>Local newsroom record · visibility follows each thread's policy</footer></body></html>"""
    _check_reduced(page, "rendered newsroom board")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Personal Daily editorial bulletin board")
    subparsers = parser.add_subparsers(dest="command", required=True)
    open_parser = subparsers.add_parser("open", help="Open a newsroom thread")
    open_parser.add_argument("--edition", required=True)
    open_parser.add_argument("--title", required=True)
    open_parser.add_argument("--topic", required=True)
    open_parser.add_argument("--author", required=True)
    open_parser.add_argument("--opening")
    open_parser.add_argument("--visibility", choices=("private", "summary", "full"))
    post_parser = subparsers.add_parser("post", help="Append a faction contribution")
    post_parser.add_argument("--edition", required=True)
    post_parser.add_argument("--thread", required=True)
    post_parser.add_argument("--author", required=True)
    post_parser.add_argument("--kind", choices=sorted(POST_KINDS), required=True)
    post_parser.add_argument("--text", required=True)
    post_parser.add_argument("--reply-to")
    post_parser.add_argument("--evidence", action="append", default=[])
    close_parser = subparsers.add_parser("close", help="Record an authoritative decision")
    close_parser.add_argument("--edition", required=True)
    close_parser.add_argument("--thread", required=True)
    close_parser.add_argument("--decided-by", default="managing-editor")
    close_parser.add_argument("--decision", required=True)
    close_parser.add_argument("--rationale", required=True)
    close_parser.add_argument("--dissent", required=True)
    close_parser.add_argument("--precedent", action="store_true")
    close_parser.add_argument("--tag", action="append", default=[])
    close_parser.add_argument("--revisit-when")
    close_parser.add_argument("--evidence", action="append", default=[])
    render_parser = subparsers.add_parser("render", help="Render threads allowed by their visibility")
    render_parser.add_argument("--edition", required=True)
    args = parser.parse_args(argv)
    try:
        edition = resolve_edition(ROOT, args.edition)
        if args.command == "open":
            result = open_thread(ROOT, edition, title=args.title, topic=args.topic, author=args.author, opening=args.opening, visibility=args.visibility)
        elif args.command == "post":
            result = post_message(ROOT, edition, args.thread, author=args.author, kind=args.kind, text=args.text, reply_to=args.reply_to, evidence_ids=args.evidence)
        elif args.command == "close":
            result = close_thread(ROOT, edition, args.thread, decided_by=args.decided_by, decision=args.decision, rationale=args.rationale, dissent_summary=args.dissent, precedent=args.precedent, tags=args.tag, revisit_when=args.revisit_when, evidence_ids=args.evidence)
        else:
            output = render_board(ROOT, edition)
            result = {"status": "PRIVATE" if output is None else "RENDERED", "output": str(output.relative_to(ROOT)) if output else None}
        print(json.dumps(result, indent=2))
    except BoardError as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, indent=2), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
