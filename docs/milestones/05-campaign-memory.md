# Milestone 05 — Campaign knowledge and memory

**Status:** Complete — verified 2026-11-30  
**Depends on:** 04  
**Goal:** preserve campaign continuity without making every NPC omniscient.

## Implementation steps

- [x] Add campaign notes, events, provenance, approval state, and visibility.
- [x] Separate common setting facts, GM-only notes, selected-NPC facts, witnessed events, and individual secrets.
- [x] Build memory review/approval and manual correction tools.
- [x] Optionally propose memories from conversations without auto-approving them.
- [x] Compose model context from the active profile and only permitted facts.
- [x] Add a campaign timeline and explicit event assignment to NPCs.
- [x] Record context/profile revisions used for each turn.
- [x] Support GM corrections without rewriting original conversation evidence.
- [x] Keep action attempts distinct from GM-resolved outcomes.
- [x] Validate the Gundren template against the established point in the campaign.

## Acceptance criteria

- A fact told privately to Gundren is not available to Sildar until explicitly shared.
- GM-only notes never enter an NPC's prompt.
- Suggested memories remain separate from approved facts.
- Characters adapt to approved events without learning unrevealed future events.
- Corrections are traceable and reflected in subsequent context.
- Campaign summaries do not silently turn speculation into canon.

## Handoff

Complete portability, packaging, diagnostics, and the full release checks.


See the [implementation plan](05-implementation-plan.md) and verification report (private local verification) for requirement-by-requirement evidence and measured limitations.
