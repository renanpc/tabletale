# Milestone 00 — Foundation and baseline

**Status:** Complete — 2026-11-30; see verification evidence (private local verification).  
**Depends on:** none  
**Goal:** establish a testable new application without destabilizing the prototype.

## Implementation steps

- [x] Define the application/module layout and development startup workflow.
- [x] Record the working Python, CUDA, inference-library, and model versions.
- [x] Select the frontend approach using a small roster/editor/audio proof.
- [x] Define stable IDs and contracts for character, conversation, profile revision, voice revision, activation, turn, and audio chunk.
- [x] Define repository interfaces, engine adapters, coordinator boundaries, and worker job states.
- [x] Establish configuration and the local data root.
- [x] Add database migrations and a minimal health/readiness endpoint.
- [x] Establish relevant test and diagnostic logging infrastructure.
- [x] Measure cold/warm prototype timing and memory usage.
- [x] Document the baseline and any justified architecture decisions.

## Execution record

1. Defined validated settings, frozen contracts, service/repository ports, and a minimal local application.
2. Added transactional migrations, readiness discovery, bounded logging, and repeatable scripts.
3. Built the React/TypeScript/Vite roster/editor/audio proof and automated interaction checks.
4. Collected fresh-process cached-weight versus warm component measurements without restarting the prototype.
5. Verified setup, tests, production build, live endpoints, and stop/start; recorded browser automation's access-denied limitation.

The first milestone provides contracts for future inference/coordination rather than a second GPU model stack. Cold in the baseline means fresh-process model initialization with existing cached weights; it does not claim a cold LM Studio load or a cleared OS cache.

## Acceptance criteria

- The new project starts independently without changing the old prototype.
- Shared engines and data ownership are explicit.
- A clean database can be created and migrated.
- Readiness distinguishes unavailable, loading, ready, and failed.
- Baseline measurements and a reproducible dependency manifest exist.

## Handoff

Proceed to the persistent character library. Do not build campaign memory or autonomous NPC interaction here.

