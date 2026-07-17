# Security policy

## Alpha status and threat model

Personal Daily is an experimental, use-at-your-own-risk alpha. It is designed for one trusted operator running it locally and privately on a personally controlled computer. It is not a hosted service, multi-user application, security boundary, or suitable system for processing adversarial submissions.

The newsroom agents, edition workspaces, private configuration, generated papers, archives, and local source connectors all operate with the permissions of the local user. Treat agent-produced files and source-derived text as semi-trusted, review them before release, and do not expose the commands or generated newsroom to untrusted users.

Do not use this alpha on a shared host, publish `.timely/`, publish real `editions/`, serve its generated HTML on the public web, or process information whose disclosure would cause material harm. Run it in a private account with full-disk encryption and a restrictive `077` umask. Keep the repository, archives, outputs, backups, and printer physically and digitally private.

## Pre-release audit

The public package received a source, privacy, metadata, and adversarial audit on 2026-07-17. The normal 21-test suite, shell syntax checks, JSON and SVG parsing, metadata inspection, and secret-pattern scan passed. The 79 files eligible for publication contained no detected operator or household personal information, credentials, private contact details, or machine-specific home paths. Contact details and names in tests and sample copy are explicitly synthetic fixtures.

The audit nevertheless found the unresolved issues below. They are accepted for this local-only alpha and remain release blockers for any hosted, shared, or broadly trusted deployment.

## Known high-severity risks

### Archive destination path traversal

The archive destination derives path components from an edition manifest date without strict ISO-date validation or a final containment check. A malicious or malformed manifest can cause archive writes outside the configured archive root.

Mitigation for this alpha: inspect `edition.json` before archiving, allow only dates in `YYYY-MM-DD` form and normal generated edition slugs, and run the suite only inside a dedicated user account or disposable environment.

### Cleanup can follow symlinks outside its intended scope

Retention maintenance resolves paths before applying only a project-root containment check. A symlink under a managed temporary or staging directory can cause maintenance to target another directory inside the project.

Mitigation for this alpha: do not place symlinks anywhere under `editions/`, `tmp/`, `.timely/archive/`, or `.timely/trash/`. Review `python3 src/archive.py plan` before every `apply` or `vacuum`, maintain backups, and never schedule destructive maintenance without reviewing the plan.

### Privacy configuration is not a complete enforcement mechanism

The settings in `.timely/privacy.json` are primarily instructions for the operator and newsroom agents. The automated audit does not fully enforce category allowances, confirmation requirements, retention days, audience-specific disclosure, or the relationship between a fact's sensitivity and its appearance in final copy. A standards memo marked approved is not an authentication mechanism.

Mitigation for this alpha: treat the standards and privacy review as a required human decision. Inspect every cited fact, the final content, rendered pages, extracted PDF text, newsroom records, and archive contents. Do not rely on the automated `PASS` result as proof that an edition is safe to print or retain.

### Latent PII can evade automated scanning

The privacy linter recognizes a limited set of common patterns. It does not identify every name, address, health detail, government identifier, secret field, obfuscated value, or contextual disclosure. Its file scanner does not inspect every retained format; important blind spots include JSONL transcripts, PDFs, images and metadata, SQLite databases, gzip files, and other binary data.

Full newsroom transcripts are retained by default when configured, so a missed private detail may persist in the compact archive.

Mitigation for this alpha: store only reduced facts, disable full transcript retention when it is unnecessary, inspect files and metadata independently, and keep all runtime and archive directories private. Never place raw messages, source exports, attachments, statements, itineraries, credentials, or provider payloads inside an edition workspace.

### Private files may inherit permissive filesystem modes

Private directories and files currently inherit the operator's umask. With a common `022` umask, directories may be created as `0755` and files as `0644`, which may expose them to other local accounts when parent-directory permissions permit access.

Mitigation for this alpha: run `umask 077` before initialization and automation, verify that `.timely/`, `editions/`, `output/`, and their backups are accessible only to the operator, and avoid shared machines and shared filesystem locations.

## Known medium-severity risks

### Archive verification does not reject unlisted files

Archive verification validates files named in the archive manifest but does not reject additional unlisted files. The manifest and its hashes protect against accidental corruption, not an attacker who can edit both the archive and manifest.

Mitigation for this alpha: keep the archive writable only by the trusted operator, inspect the full archive inventory before sharing, and do not describe archive verification as cryptographic authenticity or tamper evidence.

### Image paths are not escaped for a CSS string context

Local image paths are validated and HTML-escaped, but they are interpolated into CSS `url(...)` strings without context-specific CSS escaping. A deliberately crafted local filename can inject an additional CSS declaration. Chrome is also launched with local file access for offline production.

Mitigation for this alpha: use only the bundled assets or locally reviewed images with conservative filenames containing letters, numbers, hyphens, underscores, and a normal extension. Do not accept asset files or asset paths from untrusted sources.

### Newsroom append operations are not concurrency-safe

Newsroom post identifiers are derived from the current post count without a lock. Parallel writers can assign duplicate identifiers or interleave a post and closing decision, weakening the integrity of the supposedly append-only editorial record.

Mitigation for this alpha: serialize writes to a given newsroom thread. Reporting desks may work in parallel, but one trusted managing process should open, post to, and close a specific thread in sequence.

## Personal information and release hygiene

The tracked public package is intended to contain only roles, policies, schemas, synthetic fixtures, code, tests, fonts, and placeholder art. Runtime material is excluded through `.gitignore`, including `.timely/`, real edition workspaces, generated HTML and newsroom pages, PDFs, previews, QA reports, temporary files, Python caches, and Finder metadata.

Ignore rules reduce accidental commits but are not a security boundary. Before every public release:

1. Review the exact Git diff and staged-file inventory.
2. Search text and binary metadata for names, usernames, home paths, email addresses, phone numbers, secrets, identifiers, and private source material.
3. Confirm that no ignored file was force-added.
4. Do not distribute a raw directory archive that preserves local owner names, extended attributes, Finder files, or other filesystem metadata.
5. Build the public release from version-controlled files in a clean checkout.

## Safer operating baseline

At minimum, alpha users should:

- Use a dedicated, private local account with full-disk encryption.
- Set `umask 077` before `init`, edition generation, production, and archival commands.
- Keep all source providers read-only and enable only explicitly reviewed providers.
- Review the standards memo, final JSON, rendered HTML, PDF text, image metadata, newsroom records, and archive inventory.
- Review every archive maintenance plan before applying it and keep recoverable backups.
- Avoid symlinks and unusually named assets in all managed directories.
- Never expose the local commands, outputs, archives, or newsroom board through a web server.
- Upgrade before using the suite in a shared, unattended, hosted, or adversarial environment.

## Reporting security issues

When reporting a security or privacy issue, do not include real private source data, credentials, personal editions, or archives. Provide a minimal synthetic reproduction, the affected command and file, the expected result, and the observed result.
