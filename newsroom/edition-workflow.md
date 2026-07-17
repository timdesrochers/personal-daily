# Edition workflow

## Stages

1. **Preflight:** run `python3 src/timely.py doctor`; confirm profile, privacy policy, sources and production capabilities.
2. **Create:** run `python3 src/timely.py new`; set date, audience, timezone and cutoff in `edition.json`.
3. **Report:** run personal, money and public desks in parallel when available. Each desk writes a memo and append-only snapshot inside its directory.
4. **Deliberate:** when enabled, use the newsroom board for consequential choices. Retrieve relevant historical precedent, preserve dissent and let the managing editor close each decision.
5. **Edit:** the managing editor reconciles sources, selects a page plan, writes `reports/editor-decisions.md`, `sources.md` and `content.json`, then changes status to `standards_review`.
6. **Review:** standards and privacy editor audits evidence, voice and disclosure. A block returns the edition to the managing editor.
7. **Account:** each role records measured or estimated token usage; the managing editor reconciles the total.
8. **Audit:** run `python3 src/timely.py audit --edition <slug>`.
9. **Produce:** build HTML, proof PDF, press PDF and page previews. Record automated and visual QA, then reconcile token usage again if production used additional language-model work.
10. **Review with reader:** show the proof and record corrections or preferences with `python3 src/timely.py feedback`.
11. **Deliver:** optionally print only after a separate explicit request and printer preflight.
12. **Archive:** mark the release complete, create and verify its compact archive, then allow retention maintenance to retire the full workspace.

## Edition states

`created → reporting → editing → standards_review → approved → production → complete`

An edition may move to `blocked` with a recorded reason. A state change never deletes earlier evidence.

## Desk memo contract

Every memo contains:

- Edition and cutoff
- Sources consulted and unavailable capabilities
- Facts, inferences, discrepancies and confidence
- Recommended inclusions and display treatment
- Privacy omissions
- Blind spots
- `reuse_next_edition`

## Snapshot contract

Every snapshot follows `schemas/desk-snapshot.schema.json`. It is evidence, not page copy. A later refresh writes a new observation or versioned snapshot.

## Manual and connected modes

In manual mode, the user or agent fills desk packets from information already supplied in conversation. In connected mode, desks query only configured read-only providers. Both modes produce the same artifact contracts, allowing the editor and production system to remain provider-neutral.
