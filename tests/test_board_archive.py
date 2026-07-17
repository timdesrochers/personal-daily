from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import archive  # noqa: E402
import newsroom_board  # noqa: E402
import release  # noqa: E402
import timely  # noqa: E402
import token_usage  # noqa: E402


class BoardArchiveTests(unittest.TestCase):
    def make_root(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        shutil.copytree(ROOT / "config", root / "config")
        shutil.copytree(ROOT / "fixtures", root / "fixtures")
        shutil.copytree(ROOT / "content", root / "content")
        shutil.copytree(ROOT / "assets" / "art", root / "assets" / "art")
        timely.init_workspace(root)
        return temporary, root

    def test_demo_board_is_append_only_visible_and_privacy_linted(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, _ = timely.create_demo(root)
        slug = "what-should-lead-the-sample-edition"
        meta = timely.read_json(edition / "board" / f"{slug}.meta.json")
        self.assertEqual("closed", meta["state"])
        self.assertTrue(meta["precedent"])
        posts = (edition / "board" / f"{slug}.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(5, len(posts))
        rendered = (root / "output" / "newsroom" / edition.name / "index.html").read_text(encoding="utf-8")
        self.assertIn("Dissent preserved", rendered)
        self.assertIn("Privacy and Restraint Desk", rendered)
        with self.assertRaises(newsroom_board.BoardError):
            newsroom_board.open_thread(
                root,
                edition,
                title="Unsafe contact",
                topic="Do not retain addresses",
                author="privacy-restraint",
                opening="Contact private.person@example.com for the raw thread.",
            )
        self.assertFalse((edition / "board" / "unsafe-contact.meta.json").exists())

    def test_board_visibility_hides_private_posts_and_summary_conversation(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition = timely.new_edition(root, datetime(2026, 3, 5).date(), mode="manual")
        private = newsroom_board.open_thread(
            root,
            edition,
            title="Private planning",
            topic="Keep working notes local.",
            author="reader-service",
            opening="This private working sentence must never render.",
            visibility="private",
        )
        newsroom_board.close_thread(
            root,
            edition,
            private["slug"],
            decided_by="managing-editor",
            decision="Keep the thread private.",
            rationale="It is process-only discussion.",
            dissent_summary="No unresolved dissent.",
        )
        self.assertIsNone(newsroom_board.render_board(root, edition))
        summary = newsroom_board.open_thread(
            root,
            edition,
            title="Summary planning",
            topic="Publish only the closing record.",
            author="reader-service",
            opening="This summary-mode proposal must not render.",
            visibility="summary",
        )
        newsroom_board.close_thread(
            root,
            edition,
            summary["slug"],
            decided_by="managing-editor",
            decision="Publish the decision summary.",
            rationale="The process is less useful than the result.",
            dissent_summary="No unresolved dissent.",
        )
        output = newsroom_board.render_board(root, edition)
        self.assertIsNotNone(output)
        markup = output.read_text(encoding="utf-8")
        self.assertIn("Publish the decision summary.", markup)
        self.assertNotIn("This summary-mode proposal must not render.", markup)
        self.assertNotIn("This private working sentence must never render.", markup)

    def test_token_total_is_reconciled_and_printed(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, report = timely.create_demo(root)
        usage = timely.read_json(edition / "reports" / "token-usage.json")
        self.assertEqual(86400, usage["total_tokens"])
        self.assertEqual("mixed", usage["status"])
        self.assertEqual(6, usage["contributors"])
        html = (root / "output" / "html" / "personal-daily.html").read_text(encoding="utf-8")
        self.assertEqual(2, html.count("TOKEN USE ~86.4K MIXED"))
        self.assertEqual(usage["total_tokens"], report["token_usage"]["total_tokens"])

    def test_fallback_token_estimate_is_explicit(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition = timely.new_edition(root, datetime(2026, 3, 4).date(), mode="manual")
        (edition / "content.json").write_text('{"meta": {}}\n', encoding="utf-8")
        report = token_usage.reconcile_usage(root, edition)
        self.assertEqual("estimated", report["status"])
        self.assertEqual(0, report["contributors"])
        self.assertIn("2.5x allowance", report["basis"])

    def test_compact_archive_keeps_cited_evidence_and_history(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, _ = timely.create_demo(root)
        result = archive.archive_edition(root, edition)
        self.assertEqual("ARCHIVED", result["status"])
        self.assertEqual(10, result["selected_fact_count"])
        index_results = archive.search_history(root, "clouds")
        self.assertEqual(edition.name, index_results[0]["edition"])
        archive_path = root / index_results[0]["path"]
        evidence = json.loads((archive_path / "evidence.json").read_text(encoding="utf-8"))
        self.assertNotIn("fact-project-review", evidence["selected_fact_ids"])
        self.assertTrue((archive_path / "newsroom.md").is_file())
        self.assertTrue((archive_path / "token-usage.json").is_file())
        self.assertTrue(any((archive_path / "threads").glob("*.jsonl.gz")))
        self.assertEqual("VERIFIED", archive.verify_archive(archive_path)["status"])

    def test_release_attaches_canonical_proof_and_hashes(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, _ = timely.create_demo(root)
        proof = root / "output" / "pdf" / "personal-daily-proof.pdf"
        press = root / "output" / "pdf" / "personal-daily-press.pdf"
        qa = root / "output" / "qa" / "verification.json"
        proof.parent.mkdir(parents=True, exist_ok=True)
        qa.parent.mkdir(parents=True, exist_ok=True)
        proof.write_bytes(b"synthetic proof")
        press.write_bytes(b"synthetic press")
        qa.write_text('{"status":"PASS"}\n', encoding="utf-8")
        result = release.finalize_release(
            root,
            content=edition / "content.json",
            html=root / "output" / "html" / "personal-daily.html",
            proof=proof,
            press=press,
            qa=qa,
        )
        self.assertEqual("COMPLETE", result["status"])
        canonical = edition / "production" / "canonical-proof.pdf"
        self.assertEqual(b"synthetic proof", canonical.read_bytes())
        archived = archive.archive_edition(root, edition)
        archive_path = Path(archived["path"])
        self.assertEqual(b"synthetic proof", (archive_path / "canonical-proof.pdf").read_bytes())

    def test_maintenance_archives_before_recoverable_trash(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, _ = timely.create_demo(root)
        archive.archive_edition(root, edition)
        now = datetime(2026, 4, 1, tzinfo=timezone.utc)
        plan = archive.maintenance_plan(root, now=now)
        action = next(item for item in plan["actions"] if item.get("edition") == edition.name)
        self.assertEqual("trash_workspace", action["kind"])
        applied = archive.apply_maintenance(root, yes=True, now=now)
        self.assertFalse(edition.exists())
        trashed = root / applied["applied"][0]["trash_path"]
        self.assertTrue(trashed.is_dir())
        self.assertTrue(archive.search_history(root, "clouds"))
        historical = archive.show_history(root, edition.name)
        self.assertEqual(edition.name, historical["manifest"]["edition"])
        self.assertIn("Lead with the weather shift", historical["newsroom_digest"])
        with self.assertRaises(archive.ArchiveError):
            archive.vacuum_trash(root, yes=True, now=datetime(2026, 5, 1, tzinfo=timezone.utc))

    def test_three_daily_editions_are_capped_at_twenty_one_active(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        editions = root / "editions"
        start = datetime(2026, 3, 25, 6, tzinfo=timezone.utc)
        for index in range(24):
            observed = start + timedelta(days=index // 3, hours=(index % 3) * 6)
            slug = f"{observed.date().isoformat()}-auto-{index + 1:03d}"
            edition = editions / slug
            edition.mkdir(parents=True)
            timely.write_json(
                edition / "edition.json",
                {
                    "slug": slug,
                    "date": observed.date().isoformat(),
                    "status": "complete",
                    "data_cutoff": observed.isoformat(),
                },
            )
        plan = archive.maintenance_plan(root, now=datetime(2026, 4, 1, 23, tzinfo=timezone.utc))
        edition_actions = [item for item in plan["actions"] if item["kind"] == "archive_then_trash"]
        self.assertEqual(3, len(edition_actions))
        self.assertTrue(all("newest 21" in item["reason"] for item in edition_actions))

    def test_abandoned_unreleased_workspace_goes_only_to_recoverable_trash(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition = timely.new_edition(root, datetime(2026, 1, 1).date(), mode="manual")
        now = datetime(2026, 3, 1, tzinfo=timezone.utc)
        plan = archive.maintenance_plan(root, now=now)
        action = next(item for item in plan["actions"] if item.get("edition") == edition.name)
        self.assertEqual("trash_abandoned_workspace", action["kind"])
        self.assertIn("no archive", action["reason"])
        applied = archive.apply_maintenance(root, yes=True, now=now)
        self.assertFalse(edition.exists())
        self.assertTrue((root / applied["applied"][0]["trash_path"]).is_dir())
        self.assertFalse(any((root / ".timely" / "archive").rglob("archive-manifest.json")))


if __name__ == "__main__":
    unittest.main()
