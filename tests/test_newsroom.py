from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import privacy  # noqa: E402
import timely  # noqa: E402


class NewsroomTests(unittest.TestCase):
    def make_root(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        shutil.copytree(ROOT / "config", root / "config")
        shutil.copytree(ROOT / "fixtures", root / "fixtures")
        shutil.copytree(ROOT / "content", root / "content")
        shutil.copytree(ROOT / "assets" / "art", root / "assets" / "art")
        return temporary, root

    def test_agent_team_and_contracts_are_present(self) -> None:
        expected = {
            "managing-editor.md",
            "personal-reporter.md",
            "money-opportunities-reporter.md",
            "public-service-reporter.md",
            "standards-privacy-editor.md",
            "art-production-editor.md",
        }
        self.assertEqual(expected, {path.name for path in (ROOT / "agents").glob("*.md")})
        self.assertTrue((ROOT / "AGENTS.md").is_file())
        self.assertTrue((ROOT / "newsroom" / "source-contract.md").is_file())
        for schema in (ROOT / "schemas").glob("*.json"):
            self.assertIsInstance(json.loads(schema.read_text(encoding="utf-8")), dict)

    def test_init_and_doctor_require_customization(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        created = timely.init_workspace(root)
        self.assertEqual(6, len(created))
        report = timely.doctor(root)
        self.assertEqual("CUSTOMIZATION_REQUIRED", report["status"])
        self.assertEqual("needs_customization", report["config"]["profile"]["status"])

    def test_new_edition_has_conflict_safe_desk_ownership(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        timely.init_workspace(root)
        profile_path = root / ".timely" / "profile.json"
        profile = timely.read_json(profile_path)
        profile["reader"]["display_name"] = "Sample Reader"
        profile["reader"]["place"] = "Sample City"
        timely.write_json(profile_path, profile)
        edition = timely.new_edition(root, date(2026, 4, 6), mode="manual")
        self.assertEqual("reporting", timely.read_json(edition / "edition.json")["status"])
        for desk in timely.DESKS:
            assignment = edition / "desks" / desk / "assignment.md"
            self.assertTrue(assignment.is_file())
            self.assertIn("Write only", assignment.read_text(encoding="utf-8"))

    def test_connected_mode_requires_an_enabled_capability(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        timely.init_workspace(root)
        with self.assertRaises(timely.AuditError):
            timely.new_edition(root, date(2026, 4, 6), mode="connected")

    def test_synthetic_demo_has_complete_evidence_trail(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, report = timely.create_demo(root)
        self.assertEqual("PASS", report["status"])
        self.assertTrue((edition / "reports" / "audit.json").is_file())
        self.assertTrue((edition / "content.json").is_file())
        self.assertTrue((root / "output" / "html" / "personal-daily.html").is_file())
        self.assertEqual(13, sum(item["facts"] for item in report["desks"].values()))
        self.assertEqual(56, report["evidence_links"])
        self.assertEqual("mixed", report["token_usage"]["status"])
        self.assertTrue((edition / "board" / "what-should-lead-the-sample-edition.meta.json").is_file())
        self.assertTrue((root / "output" / "newsroom" / edition.name / "index.html").is_file())

    def test_audit_rejects_content_without_evidence_links(self) -> None:
        temporary, root = self.make_root()
        self.addCleanup(temporary.cleanup)
        edition, _ = timely.create_demo(root)
        content_path = edition / "content.json"
        content = timely.read_json(content_path)
        content["evidence_map"].pop("story-weather-2026-03-02")
        timely.write_json(content_path, content)
        with self.assertRaises(timely.AuditError):
            timely.audit_edition(root, edition)

    def test_snapshot_contract_rejects_missing_provenance(self) -> None:
        snapshot_path = ROOT / "fixtures" / "synthetic-edition" / "desks" / "public" / "snapshot.json"
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        del snapshot["facts"][0]["observed_at"]
        with self.assertRaises(timely.AuditError):
            timely.validate_snapshot(snapshot, snapshot_path)

    def test_privacy_lint_rejects_poison_fields_and_values(self) -> None:
        poison = {
            "raw_message_body": "Meet me at 100 Example Street.",
            "printable": "Contact private.person@example.com or 312-555-0199.",
        }
        issues = privacy.scan_value(poison)
        kinds = {issue.kind for issue in issues}
        self.assertIn("forbidden key", kinds)
        self.assertIn("email address", kinds)
        self.assertIn("phone number", kinds)


if __name__ == "__main__":
    unittest.main()
