# Next implementation: source-frame ownership and correction revisions

Schema 22 is deployed. Keep migrations 01–22 unchanged. Original microphone-frame ownership, queued correction, accepted boundaries, history replay, linked word-level repetition and cross-device recorder handoff are available alongside reply timing/carry-forward. Whole failed-source replacement without word analysis is also implemented; see whole recovery evidence (private local verification). These sections record the historical implemented approach, not pending software. The milestone-11/12 reports and readiness checkpoint (private local verification) distinguish verified software from the remaining acoustic/release gates.

## Shared capture clock and pre-roll

Inspect `audioCapture.ts`, the AudioWorklet processor, `recordingOutbox.ts`, capture metadata, recording normalization and source-word validation. Endpoint pre-roll may currently reuse the same PCM frames across adjacent automatic recordings. A predecessor chain establishes ordering, but does not prove which frames were reused. Add a microphone-stream UUID and monotonic original sample interval in the actual worklet clock, persisted with each frozen outbox item. A microphone restart creates a new stream. Never infer reuse from equal text or a phrase that sounds similar.

Retain the complete original recording. Normalize using a documented mapping from original frames to the analysis 16 kHz clock; test non-16 kHz browser sources and rounding. Record immutable ownership/exclusion evidence for demonstrably reused audio. Only previously accepted owned frames may be excluded from a later accepted source; held/discarded earlier captures cannot silently own and erase later words. Ambiguous straddling words or absent/invalid clocks stay held for review. Keep first/last words, deliberate repetitions and restart-separated phrases. Integrate effective word ownership with complete-group validation, group corrections, recovery decisions, deleted sources and portable packages.

Required checks include reused pre-roll, exact boundary words, a deliberate repeat from new frames, queued/reordered predecessor upload, a discarded/missing predecessor, microphone restart, non-16 kHz source and backpressure. Use actual browser PCM/AudioWorklet capture with deterministic ASR for protocol checks, then actual local ASR without claiming real-player identity accuracy.

## Atomic correction before generation

Implemented in schema 19: transactional replacement only when no reply snapshot, model output or speech exists for the corrected queued source. Append the immutable source revision and correct acquaintance effects once; retain its queue position and close policy. In-flight/generated/heard corrections retain the existing explicit GM resolution/retry policy. Do not silently regenerate heard output. Apply pending budgets atomically after revision; overflow rolls back both text and identity events.

Check editing A while B/C wait in the collection window, OOC/inaudible transitions, stale revisions, lost correction ACK, cancellation between close and freeze, and later accepted introductions. Preserve frozen casting unless explicitly reassigned.

## Accepted boundary revisions and overlap recovery

Implemented in schema 19: GM boundary split/merge revisions keep every original source word exactly once and record superseded member mappings. Do not use the legacy whole-turn editor on a multi-speaker source. Changed name subjects and within-group order remain causal; no older header acquires a later name. Unchanged casting and third-party introduction targets retain their accepted snapshots across recasting. Generated/heard evidence remains available for explicit resolution.

Schema 20 implements linked repeat/replace for accepted uncertain/overlapping word spans. It records superseded original source words, replacement recording/word ownership, reason and GM confirmation. An unrelated repetition remains new dialogue; a linked repeat withdraws old name effects and accepts the repetition at its new position without erasing any recording. Unclear overlap remains unresolved and unassigned rather than fabricated separation. See the [linked-repetition plan](11-linked-overlap-plan.md). A whole failed original capture with no usable analysis still needs a separate recovery operation.

Accepted-history source replay is implemented in schema 19, including older direct audio turns and exact accepted analysis revisions. Reference players pause one another and block microphone capture until playback stops. Schema 21 implements cross-device recovery by explicitly resuming the original technical recorder session, with exact command replay and immutable source scopes. Update migration/package/export/delete and setup documentation for every new ledger.

## Completion gates remain

Finish all milestone-11 deliverables and automated/browser/local-engine evidence before checking the remaining implementation boxes. Milestones 08/09/12 still need the actual two enrolled players and unenrolled guest, held-out calibration, acting voices, shared-room echo and sustained table/resource checks. The GM chose “Later; continue implementing”; continue independent software work without repeatedly asking or marking the goal complete.
