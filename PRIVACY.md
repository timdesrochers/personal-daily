# Privacy model

Personal Daily is designed to reduce private sources into a small number of reportable facts. The newsroom should know less than the source systems it reads.

## Public and private boundary

Tracked public material includes agent roles, editorial policy, schemas, source interfaces, synthetic fixtures, original placeholder art, the renderer and tests.

Private ignored material includes:

- `.timely/` reader profile, provider mappings, relationships and feedback
- `.timely/archive/`, its searchable index and recoverable trash
- Real `editions/` and source observations
- Credentials and connector state
- Personal portraits and attachment caches
- Generated HTML, PDFs, previews and production intermediates
- Local printer configuration

Never move private configuration or real source exports into a tracked fixture.

## Source minimization

- Query personal systems read-only by default.
- Store a reduced claim, observation time, freshness, confidence, sensitivity and opaque source reference.
- Do not retain raw messages, complete mail bodies, statements, private itineraries or provider payloads.
- Use relationship labels only after user confirmation.
- Treat absence of a completion mark or notification as incomplete evidence.

## Never store or print

- Credentials, API keys, passwords or verification codes
- Account and card numbers
- Private addresses and phone numbers
- Raw message bodies
- Booking references, seat numbers and tracking URLs
- Private attachment paths or machine-specific home-directory paths

Health, money, travel, minors, portraits and household-member details require explicit policy choices in `.timely/privacy.json`.

## Before sharing or printing

1. Run `python3 src/timely.py audit --edition <slug>`.
2. Inspect the standards memo and every privacy reduction.
3. Search source, HTML and extracted PDF text; a PDF may retain information that is not visually obvious.
4. Inspect metadata and images for names, paths, screens, addresses, license plates, location data and other identifiers.
5. Confirm that the edition audience matches the sensitivity of the copy.
6. Treat printing as a separate explicit action.

## Automated linting

`src/privacy.py` blocks common email addresses, phone numbers, home-directory paths, probable card numbers, credential-like URL parameters and explicitly forbidden JSON fields. Automated scanning is a release aid, not proof that an edition is safe. The independent standards and privacy review remains required.

The bundled sample uses fictional names, events, figures, organizations and original geometric artwork. Its `SYNTHETIC` labels are intentional.

## Newsroom and archive privacy

The newsroom board is not a license to quote raw sources. Posts cite reduced fact IDs and pass the same privacy lint as final copy. `private`, `summary`, and `full` control reader-facing rendering; all three remain private local edition data unless the operator deliberately shares them.

Compact archives intentionally retain final copy, cited facts, decisions, dissent, corrections and token-accounting basis. They live under ignored `.timely/` storage, not in the tracked repository. History search is local and its SQLite index is disposable. Before sharing an archive bundle, audit it as carefully as the printed paper.
