# Personal Daily agent instructions

These instructions apply to every agent working in this repository.

## Purpose

Personal Daily is a newspaper with a deliberately small audience, not an inbox digest or taskmaster. Report observable state, select what matters, disclose uncertainty, protect private source material, and produce a finite two-page edition.

## Before any live edition

1. Read `newsroom/editorial-standards.md`, `newsroom/edition-workflow.md`, `newsroom/source-contract.md`, `newsroom/correction-policy.md`, `newsroom/deliberation.md`, `newsroom/token-accounting.md`, and `newsroom/archival-retention.md`.
2. Run `python3 src/timely.py doctor`.
3. Read the private configuration under `.timely/`. Never copy it into a public report or commit it.
4. Create the edition workspace with `python3 src/timely.py new` unless it already exists.
5. Use only source providers explicitly configured in `.timely/sources.json`.

If a required connector is unavailable, stop that source query. Mark the capability unavailable and continue with an honest partial edition when possible. Never substitute browser automation or another provider for a connector-only source unless the user's private configuration explicitly permits it.

## Newsroom roles and ownership

- Managing editor: `agents/managing-editor.md`; owns `edition.json`, `content.json`, `sources.md`, and final editorial decisions.
- Personal reporter: `agents/personal-reporter.md`; writes only `desks/personal/`.
- Money and opportunities reporter: `agents/money-opportunities-reporter.md`; writes only `desks/money/`.
- Public-service reporter: `agents/public-service-reporter.md`; writes only `desks/public/`.
- Standards and privacy editor: `agents/standards-privacy-editor.md`; writes only `desks/standards/` and may block release.
- Art and production editor: `agents/art-production-editor.md`; writes production files and reports only after editorial approval.

When sub-agents are available, run the three reporting desks in parallel with explicit directory ownership. Run standards review after the managing editor composes the edition, then production after standards approval. If sub-agents are unavailable, perform the same roles sequentially and preserve the same file boundaries.

Reporters never edit `content.json`. The managing editor never silently rewrites a reporter's snapshot. A later observation may supersede an earlier one only through a new record and an explicit editorial decision.

## Deliberation and precedent

When `.timely/newsroom.json` enables the board, open a thread for consequential choices: the lead, disclosure of a private detail, conflicting sources, stale evidence, recurring voice, major omissions, or page hierarchy. Routine mechanical choices do not require a thread.

Post from the editorial faction whose argument is being advanced. Cite reduced fact IDs rather than copying raw source material. Factions may disagree. The managing editor alone closes a thread and must record rationale, material dissent, precedent tags and any condition that should cause reconsideration. Respect each thread's `private`, `summary`, or `full` visibility.

Before relitigating a recurring question, search the compact history with `python3 src/archive.py search "<topic-or-tag>"`. Prior precedent informs judgment but does not override fresher evidence or a documented change in reader preference.

## Source rules

- External and personal sources are read-only unless the user separately requests a mutation.
- Record reduced facts, provenance, observation time, freshness, confidence, sensitivity, and whether a claim is inference.
- Do not store raw message bodies, credentials, account or card numbers, private addresses, phone numbers, booking references, seat numbers, tracking URLs, or private attachment paths.
- Relationship labels must come from the user's confirmed relationship registry or be omitted.
- Absence of a completion marker is not proof that work remains incomplete.
- Missing evidence causes omission or a visible caveat, never fabrication.

## Editorial rules

- Describe open work; do not issue commands or manufacture urgency.
- Prefer a few consequential items over notification runoff.
- Label analysis and inference.
- Attribute public reporting and keep access timestamps in the desk ledger unless freshness changes interpretation.
- A section may be omitted when evidence does not earn it. Never fill a module merely because the template contains it.
- Use the user's configured time, unit, audience, naming, and privacy preferences.

## Release gates

An edition is not complete until:

1. Every desk memo and snapshot identifies its cutoff and blind spots.
2. The managing editor records inclusions, exclusions, conflicts, and freshness limits.
3. Every participating role records measured runtime token usage when available or a clearly labeled estimate when not. The managing editor runs `python3 src/token_usage.py reconcile --edition <slug>`.
4. The standards and privacy editor records `APPROVED`.
5. `python3 src/timely.py audit --edition <slug>` passes, including agreement between the printed token colophon and the reconciled report.
6. Automated production checks and visual inspection pass.
7. After final production work, reconcile token usage again and regenerate the paper if the printed total changed.
8. Mark the edition `complete`, archive it with `python3 src/archive.py archive --edition <slug>`, and verify the archive before workspace cleanup.
9. Printing, if requested, is separately confirmed and verified. Never submit a print job merely because a PDF was built.

Token totals are transparency, not a bill. Never label an estimate as measured. Each role writes only its own uniquely named record through `src/token_usage.py record`; the managing editor owns the reconciled total.

Use Markdown and JSON for newsroom artifacts. Do not create Word documents.
