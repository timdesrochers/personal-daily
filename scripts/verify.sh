#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3)}"
PROOF_PDF="$PROJECT_ROOT/output/pdf/personal-daily-proof.pdf"
PRESS_PDF="$PROJECT_ROOT/output/pdf/personal-daily-press.pdf"
BUILD_TMP="$PROJECT_ROOT/tmp/pdfs"
CONTENT_FILE="${CONTENT_FILE:-$PROJECT_ROOT/content/sample-edition.json}"

"$PYTHON_BIN" -m unittest discover -s "$PROJECT_ROOT/tests" -v
"$PYTHON_BIN" "$PROJECT_ROOT/src/verify.py" --content "$CONTENT_FILE" --html "$PROJECT_ROOT/output/html/personal-daily.html" --dom "$BUILD_TMP/dom.html" >/dev/null

qpdf --check "$PROOF_PDF" >/dev/null
pdfinfo "$PROOF_PDF" | grep -Eq '^Pages:[[:space:]]+2$'
pdfinfo "$PROOF_PDF" | grep -Eq '^Page size:[[:space:]]+612 x 792 pts \(letter\)'
pdffonts "$PROOF_PDF" | grep -q 'InstrumentSerif-Regular'
pdffonts "$PROOF_PDF" | grep -q 'Tinos-Regular'
pdftotext "$PROOF_PDF" "$BUILD_TMP/proof.txt"
EXPECTED_TITLE="$($PYTHON_BIN -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["meta"]["title"])' "$CONTENT_FILE")"
EXPECTED_DATE="$($PYTHON_BIN -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["meta"]["date"])' "$CONTENT_FILE")"
grep -Fq "$EXPECTED_TITLE" "$BUILD_TMP/proof.txt"
grep -Fiq "$EXPECTED_DATE" "$BUILD_TMP/proof.txt"

qpdf --check "$PRESS_PDF" >/dev/null
pdfinfo "$PRESS_PDF" | grep -Eq '^Pages:[[:space:]]+2$'
pdfinfo "$PRESS_PDF" | grep -Eq '^Page size:[[:space:]]+612 x 792 pts \(letter\)'
PDFIMAGES_HELP="$(pdfimages -h 2>&1 || true)"
if grep -q -- '-listonly' <<< "$PDFIMAGES_HELP"; then
  pdfimages -listonly "$PRESS_PDF" > "$BUILD_TMP/press-images.txt"
else
  pdfimages -list "$PRESS_PDF" > "$BUILD_TMP/press-images.txt"
fi
[[ "$(grep -Ec '5100[[:space:]]+6600' "$BUILD_TMP/press-images.txt")" -eq 2 ]]
if pdffonts "$PRESS_PDF" | tail -n +3 | grep -q '[^[:space:]]'; then
  printf '%s\n' 'Press PDF unexpectedly contains fonts.' >&2
  exit 1
fi

for page_number in 1 2; do
  preview="$PROJECT_ROOT/output/previews/personal-daily-page-$page_number-600dpi-1bit.png"
  file "$preview" | grep -q '1-bit grayscale'
done

printf '%s\n' 'Verification passed: two Letter pages, local assets, embedded proof fonts, and 600-dpi 1-bit press pages.'
