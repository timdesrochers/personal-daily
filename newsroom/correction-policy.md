# Corrections and editorial memory

## Correction classes

- `edition`: fixes a claim or presentation in one edition.
- `preference`: changes what the reader wants selected or how it is presented.
- `privacy`: restricts future use or treatment of a category or detail.
- `relationship`: corrects a name, nickname or relationship label.
- `source-authority`: identifies which source should control a class of facts.

## Required fields

Record the edition, timestamp, class, original state, corrected state, evidence or user direction, scope, and whether the correction is durable.

## Rules

- Never alter an old snapshot to hide an error.
- Edition corrections produce a new revision and decision entry.
- Durable preferences live in private editorial memory, not public fixtures.
- A one-time dislike does not automatically become a permanent prohibition.
- Privacy prohibitions take effect immediately and outrank reuse rules.
- Relationship corrections require explicit user confirmation before becoming durable.

Use `python3 src/timely.py feedback --edition <slug> --category <class> --text <note>` to record a reader note. Agents must still interpret its scope carefully before changing durable configuration.
