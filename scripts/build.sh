#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || true)}"
CHROME_BIN="${CHROME_BIN:-}"
BUILD_TMP="$PROJECT_ROOT/tmp/pdfs"
HTML_FILE="$PROJECT_ROOT/output/html/personal-daily.html"
CONTENT_FILE="${CONTENT_FILE:-$PROJECT_ROOT/content/sample-edition.json}"
PROOF_PDF="$PROJECT_ROOT/output/pdf/personal-daily-proof.pdf"
PRESS_PDF="$PROJECT_ROOT/output/pdf/personal-daily-press.pdf"

fail() { printf '%s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || fail "Missing required command: $1"; }

if [[ -z "$PYTHON_BIN" ]]; then
  fail "Python 3 was not found."
fi
if [[ -z "$CHROME_BIN" ]]; then
  for candidate in chromium chromium-browser google-chrome google-chrome-stable; do
    if command -v "$candidate" >/dev/null 2>&1; then CHROME_BIN="$(command -v "$candidate")"; break; fi
  done
fi
if [[ -z "$CHROME_BIN" && -x "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" ]]; then
  CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
fi
[[ -x "$CHROME_BIN" ]] || fail "Set CHROME_BIN to a Chrome or Chromium executable."

for command_name in pdftoppm magick img2pdf qpdf pdfinfo pdffonts pdfimages pdftotext; do
  need "$command_name"
done

mkdir -p "$BUILD_TMP" "$PROJECT_ROOT/output/html" "$PROJECT_ROOT/output/pdf" \
  "$PROJECT_ROOT/output/previews" "$PROJECT_ROOT/output/qa"

[[ -f "$CONTENT_FILE" ]] || fail "Content file not found: $CONTENT_FILE"
"$PYTHON_BIN" "$PROJECT_ROOT/src/generate.py" --content "$CONTENT_FILE" --output-html "$HTML_FILE" > "$BUILD_TMP/content-build.json"

HTML_URL="$($PYTHON_BIN -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve().as_uri())' "$HTML_FILE")"
DOM_PROFILE="$(mktemp -d "${TMPDIR:-/tmp}/personal-daily-dom.XXXXXX")"
PDF_PROFILE="$(mktemp -d "${TMPDIR:-/tmp}/personal-daily-pdf.XXXXXX")"
cleanup() {
  rm -rf -- "$DOM_PROFILE" "$PDF_PROFILE"
}
trap cleanup EXIT

"$PYTHON_BIN" "$PROJECT_ROOT/src/run_browser.py" dom --chrome "$CHROME_BIN" --url "$HTML_URL" \
  --profile "$DOM_PROFILE" --output "$BUILD_TMP/dom.html" --log "$BUILD_TMP/dom-chrome.log" > "$BUILD_TMP/dom-capture.json"

"$PYTHON_BIN" "$PROJECT_ROOT/src/verify.py" --content "$CONTENT_FILE" --html "$HTML_FILE" --dom "$BUILD_TMP/dom.html" > "$BUILD_TMP/browser-qa.json"

"$PYTHON_BIN" "$PROJECT_ROOT/src/run_browser.py" pdf --chrome "$CHROME_BIN" --url "$HTML_URL" \
  --profile "$PDF_PROFILE" --output "$PROOF_PDF" --log "$BUILD_TMP/pdf-chrome.log" > "$BUILD_TMP/pdf-capture.json"

pdftoppm -r 600 -gray "$PROOF_PDF" "$BUILD_TMP/proof-page"
for page_number in 1 2; do
  input_file="$(printf '%s/proof-page-%06d.pgm' "$BUILD_TMP" "$page_number")"
  output_file="$(printf '%s/personal-daily-page-%d-600dpi-1bit.png' "$PROJECT_ROOT/output/previews" "$page_number")"
  magick "$input_file" -threshold 70% -type bilevel -depth 1 "$output_file"
done

img2pdf -D \
  "$PROJECT_ROOT/output/previews/personal-daily-page-1-600dpi-1bit.png" \
  "$PROJECT_ROOT/output/previews/personal-daily-page-2-600dpi-1bit.png" \
  --pagesize Letter --imgsize 8.5inx11in --fit fill --output "$PRESS_PDF"

"$PROJECT_ROOT/scripts/verify.sh"
"$PYTHON_BIN" "$PROJECT_ROOT/src/release.py" \
  --content "$CONTENT_FILE" --html "$HTML_FILE" --proof "$PROOF_PDF" --press "$PRESS_PDF" \
  --qa "$PROJECT_ROOT/output/qa/verification.json" > "$BUILD_TMP/release.json"
printf 'Build complete: %s\n' "$PROJECT_ROOT/output"
