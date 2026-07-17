# Archival and retention

Three editions a day produce more than a thousand releases a year. The archive therefore separates durable editorial memory from disposable production state.

## Three storage tiers

### Active workspace

Keep recent editions in full while corrections, follow-ups and production questions remain likely. The default is seven days or twenty-one editions, whichever boundary is reached first.

### Compact authoritative archive

Every released edition is reduced to a verified bundle containing:

- Edition manifest and release hashes
- Final content and evidence map
- Only the desk facts actually cited by final content
- Editor decisions, source ledger, standards approval and audit result
- Corrections and reader feedback associated with the edition
- A permanent newsroom discussion digest
- Optionally, compressed full discussion transcripts
- Reconciled token total, status and estimation basis
- Optionally, one canonical proof PDF

The archive does not retain production DOM dumps, browser profiles, page rasters, QDF files, temporary conversions, duplicate press wrappers, rejected images or unused source observations.

Every archived file is hashed. The archive manifest records those hashes, the selected fact count, the number of content-evidence links, token usage and the policy version. Search indexes are derived and rebuildable; they are never the authority.

### Recoverable trash

Maintenance moves an archived full workspace and expired temporary artifacts into `.timely/trash/` before any permanent deletion. Trash is retained for a configurable grace period. Permanent deletion occurs only when `allow_permanent_delete` is explicitly enabled and the operator invokes the separate guarded `vacuum --yes` command.

Unreleased workspaces are not historical editions and must never be placed in the authoritative archive. The default policy moves an abandoned reporting, review, blocked, or production workspace to recoverable trash after thirty days. Interrupted archive staging is treated as temporary state and becomes eligible after twenty-four hours. Both remain recoverable during the normal trash grace period.

## Authority

The compact bundle is authoritative because it preserves the exact final content, the evidence cited by that content, the editorial rationale, dissent, corrections, source ledger and cryptographic hashes. Unused raw reporting is not required to establish what the edition published or why.

Full source systems remain the authority for facts outside the archived edition. The archive must never imply that an omitted observation did not exist.

## Maintenance cadence

For automated operation:

- After every completed edition: archive and verify the compact bundle.
- Daily: run maintenance planning; archive eligible completed editions and move verified old workspaces and temporary files to trash.
- Weekly: rebuild the search index and inspect disk usage.
- After the grace period: permanently delete expired trash only if the private policy explicitly allows it.

All maintenance commands default to a plan or non-destructive archive operation. Applying workspace moves or permanent deletion requires explicit flags.

## Corrections

An archived edition is immutable. A later correction creates a correction record or a new revision referencing the original archive. Rebuilding an archive never overwrites history silently.
