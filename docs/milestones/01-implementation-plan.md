# Milestone 01 implementation plan

Status: complete — 2026-11-30. Scope: persistent library; voice assignment and conversations remain later milestones. See verification (private local verification).

1. Add a forward-only migration for campaigns, character metadata, drafts, immutable profile revisions, portraits, and response-default settings. Preserve migrations 1 and 2.
2. Implement a transactional SQLite repository with version-checked writes, independent duplication, soft archive/restore, template provenance, and revision restoration as a new revision.
3. Expose validated library APIs. Reject stale writes with 409 and return the current version. Support global response defaults plus per-character overrides.
4. Replace sample-only UI with real campaign selection and roster CRUD, filters, profile editor, explicit Save draft / Publish revision, revision browsing, portraits, and conflict recovery.
5. Verify clean install and schema-2 upgrade, restart persistence, three independent characters, template/revision safety, portrait handling, filtering, defaults, and simultaneous edits. Run the full suite/build and update milestone evidence.

Draft save is explicit. Unsaved changes block accidental navigation with a confirmation. Existing draft data is stored in SQLite and survives restart. Applying a historical profile never rewrites history. No engine starts or speech plays on selection.

