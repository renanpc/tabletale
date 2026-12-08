# Milestone 04 — Reliable conversation workspace

**Status:** Complete — verified 2026-11-30  
**Depends on:** 03  
**Goal:** deliver the first usable multi-character voice application.

## Implementation steps

- [x] Build the persistent roster plus active-NPC workspace.
- [x] Add automatic voice detection, push-to-talk, and typed input.
- [x] Add Send speech, Stop playback, configurable interruption, and replay.
- [x] Support transcript review/correction before submission.
- [x] Show accurate loading, recording, transcription, generation, synthesis, playback, and recovery states.
- [x] Prepare engines before displaying readiness.
- [x] Capture complete multi-sentence interruptions and supersede old output safely.
- [x] Validate model stream completion; retry or report empty/incomplete replies.
- [x] Record generated text separately from audio chunks and playback receipts.
- [x] Bound conversation context and preserve original transcripts when summarizing.
- [x] Apply profile drafts at explicit safe boundaries and retain per-turn revisions.
- [x] Handle browser refreshes, disconnects, LM Studio restarts, and missing assets.

## Acceptance criteria

- A GM can run a sustained session with several NPCs and independent voices.
- Every selected character starts silently and responds only to directed input.
- Multi-sentence speech is captured and answered as a complete turn.
- Barge-in stops playback while retaining the complete new utterance.
- Text and audio are available; failed playback has visible recovery controls.
- History survives restart and follows the selected character.
- No indefinite loading or successful empty reply.
- Interrupted output is not recorded as fully heard or as a resolved action.

## Delivery

This is the first useful release target. Keep campaign memory manual until milestone 05.

All acceptance criteria passed. See the [implementation plan](04-implementation-plan.md), [workspace guide](../voice-workspace.md) and verification report (private local verification) for evidence and measured limits, including the headless microphone fixture and HTTP-boundary restart check.

