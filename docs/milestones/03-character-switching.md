# Milestone 03 — Safe character switching

**Status:** Complete — 2026-11-30; see verification and acceptance audit (private local verification).  
**Depends on:** 01, 02  
**Goal:** switch active NPCs without losing state or mixing their output.

## Implementation steps

- [x] Implement the server-authoritative active-character/conversation coordinator.
- [x] Add activation IDs and ordered events to configuration, turns, text, and audio.
- [x] Persist independent conversations and selected profile/voice revisions.
- [x] Implement activation acknowledgement before microphone submission.
- [x] On switch, stop playback, suspend submission, save state, and invalidate obsolete jobs.
- [x] Track actual worker availability after cancellation.
- [x] Reject late results in both backend and frontend.
- [x] Add backpressure and active-conversation priority to bounded queues.
- [x] Add new/resume/archive conversation selection.
- [x] Define reconnect recovery without duplicate turn submission.

## Acceptance criteria

- Switch among at least three NPCs and resume each correct history.
- Switch during all stages: recording, transcription, LLM generation, synthesis, and playback.
- No stale audio or text appears as the newly activated NPC.
- Rapid repeated switches settle on the last acknowledged selection.
- Switching does not reload a separate language model for each NPC.
- Failed activation leaves a clear, recoverable state.

## Handoff

Build the full conversation workspace on this coordinator.

