# Milestone 01 — Persistent character library

**Status:** Complete — 2026-11-30; verification evidence (private local verification).  
**Depends on:** 00  
**Goal:** manage and persist multiple character definitions.

## Implementation steps

- [x] Implement campaign and character records and migrations.
- [x] Build campaign selection and the roster with search, tags, favorites, and optional portraits.
- [x] Implement create, edit, duplicate, archive, and restore.
- [x] Add the freeform profile editor with the optional structured template.
- [x] Save drafts and immutable profile revisions.
- [x] Add the Gundren campaign-based starting template and source notes.
- [x] Expose profile revision selection/restoration without losing previous versions.
- [x] Store response preferences with character/global default inheritance.
- [x] Ensure separate browser sessions cannot silently overwrite a newer saved revision.

Implementation sequence: [execution plan](01-implementation-plan.md). Usage/API/storage details: [library guide](../library.md).

## Acceptance criteria

- At least three characters can be created with independent names and profiles.
- Profiles include editable personality, history, knowledge, and intentions.
- Data and drafts survive refresh and application restart.
- Editing a duplicate does not change its source character.
- Bundled template updates do not overwrite edited profiles.
- No NPC speaks merely because it was created or selected.

## Handoff

Add voice assets and presets next; this milestone does not require live microphone conversations.

