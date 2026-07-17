from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import generate  # noqa: E402
import verify  # noqa: E402


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = json.loads(generate.CONTENT.read_text(encoding="utf-8"))

    def test_sample_content_validates(self) -> None:
        qa = generate.validate(self.data)
        self.assertTrue(qa["content_ids_unique"])
        self.assertTrue(qa["evidence_links_complete"])
        self.assertTrue(qa["local_images"])

    def test_html_generation_and_static_verification(self) -> None:
        generate.generate()
        source = generate.OUTPUT_HTML.read_text(encoding="utf-8")
        verify.verify_html(source, self.data)
        self.assertNotRegex(source, r"https?://")

    def test_sample_is_explicitly_synthetic(self) -> None:
        rendered = json.dumps(self.data).casefold()
        self.assertIn("synthetic", rendered)
        self.assertIn("sample", rendered)

    def test_twelve_hour_display_times_keep_canonical_sort_keys(self) -> None:
        data = copy.deepcopy(self.data)
        data["meta"]["time_format"] = "12-hour"
        event = data["page1"]["weather"]["days"][0]["events"][1]
        event["display_time"] = "10:00 A.M."
        qa = generate.validate(data)
        self.assertEqual("12-hour", qa["time_system"])


if __name__ == "__main__":
    unittest.main()
