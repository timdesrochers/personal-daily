🚩 (this project sucks, btw, but the idea is worth building on) 🚩

# Personal Daily

Personal Daily is an offline-first newsroom for producing a compact two-page newspaper for one reader or household. It combines provider-neutral reporting roles, evidence and privacy contracts, editorial review, a reproducible HTML/PDF press pipeline, and a complete synthetic demonstration.

The project is designed around a simple rule: missing evidence produces an omission or caveat, never invented personal knowledge.

Everything tracked in this repository is shareable sample material. Real profiles, provider selections, relationships, source observations, editions and feedback live in ignored local directories.

## Two-minute demo

The demo requires only Python 3.10 or newer and never accesses the network or a personal account.

```sh
python3 src/timely.py demo
```

This creates a complete synthetic edition under `editions/` with:

- Independent personal, money, public and standards desk memos
- Structured, provenance-bearing evidence snapshots
- Managing-editor decisions and source ledger
- A full, privacy-cleared faction debate on the vintage newsroom board
- Standards approval
- Measured-and-estimated role token records with a reconciled printed total
- Final content and audit report
- Generated offline HTML

Open `output/html/personal-daily.html` to inspect the paper. The synthetic fixture demonstrates the newsroom trail as well as the final page.

Open `output/newsroom/<edition-slug>/index.html` to inspect the example editorial discussion and its closing precedent.

## Full proof and press build

PDF production additionally requires:

- Chrome or Chromium
- Poppler (`pdftoppm`, `pdfinfo`, `pdffonts`, `pdfimages`, `pdftotext`)
- ImageMagick (`magick`)
- qpdf
- img2pdf

On macOS with Homebrew:

```sh
brew install poppler imagemagick qpdf img2pdf
```

On Ubuntu or Debian, package names vary, but are commonly:

```sh
sudo apt-get update
sudo apt-get install -y chromium-browser imagemagick img2pdf poppler-utils qpdf
```

Run:

```sh
make build
```

Set `CHROME_BIN=/path/to/chrome` when Chrome is not discoverable. Build a selected composed edition with:

```sh
CONTENT_FILE="editions/<slug>/content.json" make build
```

The production build writes:

- `output/html/personal-daily.html`
- `output/pdf/personal-daily-proof.pdf`
- `output/pdf/personal-daily-press.pdf`
- `output/previews/personal-daily-page-{1,2}-600dpi-1bit.png`
- `output/qa/content.json` and `output/qa/verification.json`

The proof preserves selectable text and embedded fonts. The press PDF contains exactly two full-page 5100x6600 one-bit grayscale images at 600 dpi. The build never submits a print job.

When `CONTENT_FILE` points to `editions/<slug>/content.json`, a successful build also copies the canonical proof into that edition, records release hashes, marks the manifest complete, and reruns the editorial audit. A sample-content build does not modify an edition.

## Create your newsroom

Initialize private, ignored configuration:

```sh
python3 src/timely.py init --interactive
```

Use `python3 src/timely.py init` without the flag to copy the templates for manual editing or automation.

Edit:

```text
.timely/profile.json
.timely/privacy.json
.timely/sources.json
.timely/relationships.json
.timely/newsroom.json
.timely/retention.json
```

Then run:

```sh
python3 src/timely.py doctor
```

`doctor` reports configuration state, enabled reporting capabilities, provider mappings, missing production commands and whether a full build is possible. The supplied profile deliberately remains `CUSTOMIZATION_REQUIRED` until the sample reader name and place are replaced.

Provider selection is private and explicit. The newsroom requests capabilities such as `mail`, `calendar`, `planner`, `messages`, `finance`, `weather`, `news`, `jobs`, and `local_events`; `.timely/sources.json` maps those capabilities to providers available in the user's agent environment. Agents may not silently use another access route when a configured provider is unavailable.

## Run an edition

Create a manual workspace:

```sh
python3 src/timely.py new --date today --mode manual
```

Or create a connected workspace after configuring providers:

```sh
python3 src/timely.py new --date today --mode connected
```

Then ask an agent working in this repository to produce the edition. [AGENTS.md](AGENTS.md) directs it to use the newsroom personas, run reporting desks independently, reconcile evidence through the managing editor, obtain standards approval, audit the edition and only then enter production.

The six operating roles are:

- Managing editor
- Personal and assignment reporter
- Money and opportunities reporter
- Public-service reporter
- Standards and privacy editor
- Art and production editor

When sub-agents are available, the reporting desks can run in parallel with separate file ownership. The workflow remains usable sequentially when they are not.

They can argue from seven editorial factions: Reader Service, Privacy and Restraint, Personal Relevance, Public Context, Continuity and Voice, Art and Production, and the Managing Editor. Factions are perspectives used to sharpen judgment; they are not invented human staff members.

## Manual, connected and partial editions

Manual mode uses facts already supplied by the reader or entered into desk packets. Connected mode allows reporters to query only the read-only providers declared in `.timely/sources.json`. Both modes produce the same memos and evidence snapshots.

A partial edition is valid. If the reader connects only weather and calendar, the editor should produce a modest paper from those sources and omit unsupported money, correspondence or culture coverage. The bundled renderer currently exposes fixed structural slots; the editor may retitle and substitute those modules with supported material, but larger page-plan changes require intentional CSS and test updates.

## Edition artifacts

Every edition lives under `editions/<slug>/`:

```text
edition.json
content.json
sources.md
desks/
  personal/{assignment.md,memo.md,snapshot.json}
  money/{assignment.md,memo.md,snapshot.json}
  public/{assignment.md,memo.md,snapshot.json}
  standards/{assignment.md,memo.md,snapshot.json}
reports/
  editor-decisions.md
  token-usage.json
  token-usage-parts/
  audit.json
board/
  <thread>.meta.json
  <thread>.jsonl
  <thread>.summary.md
production/
```

Desk snapshots are append-only evidence, not page copy. Reporters never edit final content. The managing editor alone integrates the edition, and the standards editor independently approves or blocks it.

Audit a composed edition with:

```sh
python3 src/timely.py audit --edition <slug>
```

The audit checks desk identity, required fact provenance, timestamps, confidence, sensitivity, duplicate IDs, standards approval, content structure, local assets and privacy linting.

It also requires the token total printed in the folio to match the reconciled edition report.

## The optional newsroom board

The board is an append-only local bulletin board for decisions that benefit from real argument: the lead, sensitive disclosure, source conflicts, stale facts, major omissions, recurring voice, and page hierarchy. Its visibility is configured in `.timely/newsroom.json`:

- `private` keeps the discussion inside the edition workspace.
- `summary` exposes only the closing decision, rationale, and dissent.
- `full` renders every privacy-cleared post and reply.

Example workflow:

```sh
python3 src/newsroom_board.py open \
  --edition <slug> \
  --title "What should lead?" \
  --topic "Choose the most consequential verified service item." \
  --author reader-service \
  --opening "The morning transport disruption has the strongest immediate effect."

python3 src/newsroom_board.py post \
  --edition <slug> \
  --thread what-should-lead \
  --author privacy-restraint \
  --kind challenge \
  --reply-to p0001 \
  --evidence fact-transport-status \
  --text "Use only the public service effect; omit the private itinerary."

python3 src/newsroom_board.py close \
  --edition <slug> \
  --thread what-should-lead \
  --decision "Lead with the public transport disruption." \
  --rationale "It is fresh, verified, and changes the reader's morning." \
  --dissent "Privacy and Restraint required removal of the private itinerary; adopted." \
  --precedent \
  --tag lead-selection

python3 src/newsroom_board.py render --edition <slug>
```

The managing editor is the configured closing authority. Every closing decision preserves dissent and may carry precedent tags plus a condition for reconsideration. Archived summaries become a searchable editorial common law, allowing the paper's voice to accumulate without forcing future editions to reread every transcript.

## Token usage on every paper

Each participating role records its own non-overlapping total. Use runtime telemetry when it exists:

```sh
python3 src/token_usage.py record \
  --edition <slug> \
  --role personal-reporter \
  --total 18420 \
  --status measured \
  --basis "Agent runtime usage report"
```

When telemetry is unavailable, record the best defensible estimate with `--status estimated` and explain the basis. Then reconcile:

```sh
python3 src/token_usage.py reconcile --edition <slug>
```

The paper prints one compact colophon on both pages: for example `TOKEN USE 82.1K MEASURED`, `TOKEN USE ~82.1K MIXED`, or `TOKEN USE ~82.1K EST.` The full report states coverage and methodology. If no role records exist, the reconciler makes an explicitly approximate fallback from retained edition text and allows for unretained prompt and deliberation context. It never presents that fallback as telemetry or as a monetary cost.

Reconcile again after any language-model-assisted production or correction pass, then regenerate the paper if the total changed.

## Long-running archive and cleanup

At three editions per day, keeping every workspace would retain more than a thousand copies of temporary production state each year. Personal Daily therefore uses three tiers:

1. Recent full workspaces under `editions/` for correction and production follow-up. The default window is seven days or the newest twenty-one completed editions.
2. Immutable compact bundles under `.timely/archive/`, containing final copy, only evidence cited by that copy, decisions, standards approval, audit, newsroom digest and optional compressed transcripts, token accounting, corrections, one optional canonical proof, and SHA-256 hashes.
3. Recoverable `.timely/trash/` for expired workspaces and temporary files during a fourteen-day grace period.

Archive every completed edition immediately:

```sh
python3 src/archive.py archive --edition <slug>
python3 src/archive.py verify --edition <slug>
```

An unattended catch-up job can safely process every completed workspace; already archived editions are verified rather than duplicated:

```sh
python3 src/archive.py archive-all
```

Search or retrieve the durable record after its full workspace is gone:

```sh
python3 src/archive.py search "lead-selection"
python3 src/archive.py show --edition <slug>
```

The SQLite search index is derived and rebuildable. The bundle's final content, cited evidence, rationale, dissent, corrections, and file hashes are the authority:

```sh
python3 src/archive.py rebuild-index
```

Safe maintenance is deliberately split into review, recoverable movement, and optional destruction:

```sh
python3 src/archive.py plan
python3 src/archive.py apply --yes
python3 src/archive.py vacuum --yes
```

`apply` archives and verifies any missing bundle before moving a full workspace to trash. It never permanently deletes. `vacuum` operates only on expired trash and refuses to run unless `.timely/retention.json` explicitly sets `allow_permanent_delete` to `true`; the safe default is `false`.

Unreleased or blocked workspaces never enter authoritative history. By default they move intact to recoverable trash after thirty days, while interrupted archive staging becomes eligible after twenty-four hours. Both thresholds are private configuration and can be lengthened.

Malformed manifests are reported under `skipped` for manual review and are never silently retired; one damaged workspace does not hide the maintenance plan for healthy editions.

For unattended use, archive after each successful edition, run `archive-all`, `plan`, and `apply --yes` daily, rebuild the index weekly, and leave `vacuum` manual until the operator is comfortable with the grace period. Interrupted or failed editions are never archive candidates; only the separately configured abandoned-workspace rule may move them intact to recoverable trash.

## Record reader feedback

Reader corrections and preferences are private editorial evidence:

```sh
python3 src/timely.py feedback \
  --edition <slug> \
  --category preference \
  --scope durable \
  --text "Use fewer job listings unless one is unusually strong."
```

Categories are `edition`, `preference`, `privacy`, `relationship`, and `source-authority`. Feedback is appended under `.timely/feedback/` and never rewrites historical snapshots.

## Repository map

- `AGENTS.md`: executable newsroom orchestration and safety rules
- `agents/`: six provider-neutral editorial personas
- `newsroom/`: standards, evidence, correction, edition and production contracts
- `newsroom/deliberation.md`: faction debate, visibility and precedent rules
- `newsroom/archival-retention.md`: authoritative compaction and cleanup policy
- `newsroom/token-accounting.md`: measured, mixed and estimated usage rules
- `config/`: safe private-configuration templates
- `schemas/`: profile, privacy, source, relationship, edition, desk-snapshot and content contracts
- `fixtures/synthetic-edition/`: complete safe evidence trail
- `src/timely.py`: initialization, doctor, edition, demo, audit and feedback commands
- `src/newsroom_board.py`: append-only threads, closing decisions, digests and forum rendering
- `src/token_usage.py`: per-role usage capture, fallback estimation and printed reconciliation
- `src/archive.py`: compaction, verification, history search, recoverable cleanup and guarded vacuuming
- `src/release.py`: canonical proof capture, release hashes and final audit attachment
- `src/run_browser.py`: bounded Chrome capture that verifies output and leaves no orphan browser processes
- `src/privacy.py`: artifact privacy linting
- `src/generate.py`: content validation, escaping, layout and HTML generation
- `src/verify.py`: static and browser-geometry verification
- `scripts/`: proof and press build pipeline
- `assets/fonts/`: Instrument Serif and Tinos with SIL Open Font License files
- `assets/art/`: original geometric sample art with no real people or places
- `tests/`: newsroom, privacy, orchestration and production regression tests

## Development

```sh
make test
make demo
make doctor
```

Add `?gridOverlay=1` to the generated HTML URL to display the 12-column construction grid or `?paperColor=%23f8f5eb` to preview another paper color. Rendering is offline.

## Privacy boundary

Tracked files contain no real source records, relationships, portraits, credentials, account information, home-directory paths or printer configuration. `.timely/`, `editions/`, generated outputs and temporary production files are ignored by Git. See [PRIVACY.md](PRIVACY.md) before connecting personal sources.

## Fonts and software licensing

Personal Daily's code and documentation are distributed under the MIT License; see [LICENSE](LICENSE). Instrument Serif and Tinos are redistributed under the SIL Open Font License, with their license texts included beside the font files.
