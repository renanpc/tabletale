# Milestone 06 — Packaging, portability, and release

**Status:** Complete — verified 2026-11-30  
**Depends on:** 05  
**Goal:** make the application maintainable, recoverable, and convenient to run.

## Implementation steps

- [x] Add a managed launcher with clear service ownership, health checks, startup progress, and clean shutdown.
- [x] Keep LM Studio model ownership explicit; do not stop unrelated services.
- [x] Add settings for inference connection, audio devices where supported, retention, cache limits, and data location.
- [x] Add diagnostics for engine readiness, GPU usage, job queues, latency, playback, and recent failures.
- [x] Implement versioned character/campaign export packages.
- [x] Validate imports, safe asset paths, ID collisions, and schema compatibility.
- [x] Implement consistent database-and-assets backups and restore into a separate directory.
- [x] Add migration recovery and pre-update backups.
- [x] Add disk usage reporting and safe retention cleanup.
- [x] Verify offline runtime after initial installation/model downloads.
- [x] Document setup, voice configuration, switching, recovery, updates, and portability.
- [x] Evaluate an optional desktop wrapper only after the browser application is stable.
- [x] Run the complete verification plan and record measured performance and limitations.

## Acceptance criteria

- A fresh setup can launch the application through the documented workflow.
- A campaign exports and restores with profiles, voices, knowledge, conversations, and asset associations intact.
- Backups remain consistent while the application has data to save.
- Restarting the app or LM Studio does not corrupt or lose saved characters.
- Updating preserves data and has a tested recovery path.
- Relevant automated checks and the sustained multi-character session pass.
- The old prototype remains available until the new application's release gates pass.

## Release handoff

Publish local release notes, a dependency/model manifest, verification results, and known limitations. Advanced autonomous scenes and remote access remain separate future milestones.


See the [implementation plan](06-implementation-plan.md) and verification report (private local verification) for requirement-by-requirement evidence and measured limitations.
