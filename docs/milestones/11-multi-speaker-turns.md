# Milestone 11 — Speaker changes, grouped contributions and overlap recovery

**Status:** In progress — schema 22 adds whole failed-source recovery; room/release gates remain
**Depends on:** 09–10  
**Goal:** preserve several players' contributions when a capture contains more than one speaker.  
**Relative size:** Large; exact segmentation adapter depends on measured quality and latency.

## Implementation steps

Follow the [concrete implementation sequence](11-implementation-plan.md).

- [x] Select/pin a local segmentation/diarization adapter using the documented candidate comparison and artifact/license review. INT8 is the reviewed-mode choice; measured separation/latency misses prevent automatic acceptance.
- [x] Produce timestamped speaker segments instead of assigning one embedding to a mixed recording. Clean utterances are matched independently; source-local labels are hints.
- [x] Align segment boundaries with Whisper timestamps; preserve complete source-word ownership and original frame intervals. Schema 18 verifies reused PCM, holds ambiguous boundary words and keeps proven reuse inaudible after explicit review. Real-room retention/acting/overlap quality gates remain unmeasured.
- [x] Route clean segments through the existing matching/casting/contact pipeline; retain unresolved/overlapping spans for review. Short, uncertain and overlapping spans remain unassigned.
- [x] Introduce ordered input groups so the NPC receives every accepted participant's complete words and the correct per-utterance identity snapshot. Atomic source-word coverage and immutable source bindings are verified; missing-upload chain recovery remains separate work below.
- [x] Apply within-group introduction events in source order before freezing subsequent references, without inventing causal knowledge for earlier utterances. Verified for reviewed text/audio groups and accepted boundary revisions.
- [x] Add a bounded configurable group-close window, pause/manual-submit controls and deterministic reply-addressee defaults. Schema 17 adds 0–2500 ms automatic close, explicit reviewed close, pause/answer controls and held-input visibility.
- [x] Update interruption/continuation so rapid B/C contributions do not overwrite each other while the NPC is replying to A. Schema 17 freezes all unanswered source revisions in one reply; generated/unplayed speech never becomes heard coverage. Full acoustic capture-boundary gates remain open.
- [x] Add transcript splitting/merging and overlap-repeat controls with stable acceptance IDs. Schemas 19–20 add accepted boundary lineage and explicit linked repetition for original source-word groups. Schema 22 adds whole failed-capture recovery without fabricated original words, durable full-review reservations and explicit source-ordered commit; acoustic acceptance gates below remain open.
- [x] Keep simultaneous-speech source separation outside the guaranteed feature; explain unresolved overlap rather than silently inventing clean statements.

## Acceptance criteria

- [ ] A says “What do you pay?” and B asks “Where is the wagon going?” in one recording; the NPC answers both with correct attribution.
- [ ] Reordered/duplicated network deliveries do not change source order or produce duplicate introductions/replies.
- [ ] Two people overlapping are flagged or separated only when the chosen adapter's supported behavior passes validation.
- [ ] Manual correction of a boundary/identity does not duplicate or drop a player's words.
- [ ] Unknown/uncertain segments do not inherit a nearby known participant's name.
- [ ] NPC response metadata targets allowed contacts only, while spoken audio contains no tracking JSON or private labels.
- [ ] The group-close/segmentation latency and worker contention meet the measured budget or fall back to reviewed mode.

## Evidence and handoff

Own SC-12–14 and related SC-04, SC-09, SC-16–20. Record word retention, segment/speaker attribution, overlap recovery and group latency. A batch diarization demo alone does not satisfy the live input/queue requirements.

Current partial runtime evidence and observed limits (private local verification) does not close these acceptance criteria.
