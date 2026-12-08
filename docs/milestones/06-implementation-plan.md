# Milestone 06 implementation plan

Status: complete. Deliver a recoverable local release without taking ownership of LM Studio or the prototype.

1. Add a managed launcher with process identity, health-gated startup/browser opening, progress and graceful application shutdown with bounded owned-process fallback.
2. Expose validated connection/runtime/retention/cache/data-location settings, microphone/output selection where supported, readiness, GPU/disk/queue/timing/playback/failure diagnostics.
3. Implement versioned campaign/character packages with records and selected assets, content hashes, safe paths, schema compatibility checks, preview and explicit import. Remap colliding identities and retain associations; exclude credentials, machine paths and model weights.
4. Implement consistent online database-and-assets backups, verified restore into a new directory, pre-migration/update backups and tested recovery. Never overwrite the active library during restore.
5. Report disk usage and preview safe cleanup of derived artifacts, protecting source/reference assets and active work. Missing cleaned clips remain explicitly regenerable.
6. Build a redistributable source/application bundle and dependency/model manifest; verify documented fresh setup, offline cached runtime, full regression/browser checks, sustained multi-NPC use, portability and measured performance. Document browser-first desktop-wrapper evaluation and limitations.

Acceptance evidence, local release notes and the final requirement audit will be saved before marking this milestone complete.

Completed evidence: milestone verification (private local verification).
