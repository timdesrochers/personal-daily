#!/usr/bin/env python3
"""Verify content, generated HTML, and browser-reported layout geometry."""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

from generate import CONTENT, OUTPUT_HTML, ROOT, validate


def extract_dom_qa(markup: str) -> dict:
    match = re.search(
        r'<pre id="qa-json"[^>]*data-ready="true"[^>]*>(.*?)</pre>',
        markup,
        re.S,
    )
    if not match:
        raise ValueError("Browser QA payload is missing or was not ready")
    return json.loads(html.unescape(match.group(1)))


def verify_html(source: str, data: dict) -> None:
    if source.count('<section class="page" data-page=') != 2:
        raise ValueError("Generated HTML must contain exactly two page sheets")
    if source.count('<div class="master-grid"') != 2 or source.count("<span></span>") != 24:
        raise ValueError("Each page must carry a 12-column debug overlay")
    if re.search(r'''(?:src|href)=["'](?:https?:)?//''', source, re.I):
        raise ValueError("Generated HTML contains a remote resource")
    expected_backgrounds = 1 + len(data["page2"]["people"]["items"])
    if source.count("background-image:url(") != expected_backgrounds:
        raise ValueError(f"Expected {expected_backgrounds} local background images")
    if re.search(r"gradient\s*\(|\bopacity\s*:", source, re.I):
        raise ValueError("Forbidden gradient or opacity effect found")


def verify_browser(qa: dict) -> None:
    if qa["pageCount"] != 2:
        raise ValueError("Browser did not render exactly two pages")
    for page in qa["pageBoxes"]:
        geometry = (page["width"], page["height"], page["scrollWidth"], page["scrollHeight"])
        if geometry != (816, 1056, 816, 1056):
            raise ValueError(f"Page box is not exact US Letter geometry: {page}")
    if qa["outOfBounds"] or qa["overflow"]:
        raise ValueError(f"Browser layout failure: {qa}")
    if qa["duplicateContentIds"]:
        raise ValueError(f"Duplicate rendered IDs: {qa['duplicateContentIds']}")
    if not all(qa["fonts"].values()):
        raise ValueError(f"A required font failed to load: {qa['fonts']}")
    if set(qa["headlineWeights"]) != {"400"}:
        raise ValueError("A display headline is not weight 400")
    if any(not family.startswith("Helvetica") for family in qa["agateFamilies"]):
        raise ValueError(f"Source or credit text is not Helvetica: {qa['agateFamilies']}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dom", type=Path, help="Chrome --dump-dom output to verify")
    parser.add_argument("--content", type=Path, default=CONTENT, help="Edition content JSON")
    parser.add_argument("--html", type=Path, default=OUTPUT_HTML, help="Generated HTML")
    args = parser.parse_args()

    data = json.loads(args.content.read_text(encoding="utf-8"))
    content_qa = validate(data, output_html=args.html)
    source = args.html.read_text(encoding="utf-8")
    verify_html(source, data)

    report: dict[str, object] = {"status": "PASS", "content": content_qa, "html": True}
    if args.dom:
        browser_qa = extract_dom_qa(args.dom.read_text(encoding="utf-8"))
        verify_browser(browser_qa)
        report["browser"] = browser_qa

    report_path = ROOT / "output" / "qa" / "verification.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
