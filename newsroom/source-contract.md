# Source and evidence contract

## Capability model

The newsroom asks for capabilities, not brands: `mail`, `calendar`, `planner`, `messages`, `finance`, `weather`, `news`, `local_events`, `jobs`, `culture`, `people_art`, and `printer`. `.timely/sources.json` maps available capabilities to user-selected providers and desk owners.

Provider choice is private configuration. Agents must not substitute another provider or access route when a capability is unavailable.

## Read-only default

Reporting is read-only. Reading an item must not mark it read when the provider supports nonmutating access. Reporters do not send, archive, delete, react, transfer funds, update expenses, apply for jobs, change calendars, or submit print jobs.

## Reduced observations

Snapshots contain reduced facts, not raw source records. Each fact must include:

- Stable lowercase kebab-case ID
- Claim or structured value
- Source capability and provider label
- Observation time
- Fresh-until time or explicit nonvolatile status
- Confidence: high, medium or low
- Sensitivity: public, personal, sensitive or restricted
- Whether it is inference
- Printable reduction, when applicable

Opaque local source references are allowed for later verification. Credentials, tracking URLs, raw bodies and provider-internal payloads are not.

## Authority and reconciliation

The user profile identifies authoritative sources for schedules, important work, relationships and other personal state. Source authority does not erase freshness: a stale authoritative ledger remains stale. Cross-check material facts when a second suitable source exists.

When sources disagree, retain both observations and ask the managing editor to record the resolution. Never overwrite an earlier snapshot.

## Failure behavior

- Connector unavailable: mark capability unavailable and omit dependent claims.
- Query failed: record the error class without secrets and retain the previous fact only if visibly dated.
- Source blocked automation: use an explicitly configured alternative or omit.
- No evidence: omit the section.
- Ambiguous private evidence: reduce, generalize or omit.

## Retention

Real source snapshots and editions are private by default and ignored by version control. Users choose a retention period in `.timely/privacy.json`. Public fixtures must be synthetic.
