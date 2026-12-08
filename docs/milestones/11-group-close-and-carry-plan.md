# Next implementation: group close and interruption carry-forward

The software sequence below is implemented: reply timing/carry-forward in schema 17, original frames in 18, queued/accepted-boundary correction in 19, linked repetition in 20, recorder handoff in 21 and whole failed-capture recovery in 22. Keep migrations 01–22 unchanged. The body records historical design and before-change behavior; it is not a current defect/backlog list. See the milestone-11 evidence (private local verification), whole recovery (private local verification) and readiness checkpoint (private local verification). Actual-room calibration/echo/release gates remain separate and unmeasured.

## Accepted input and delivered replies are separate

The current `WorkspaceStore.interrupt` marks every pending turn interrupted. A later source group can therefore leave accepted B/C questions only in history, where the model may ignore them. Preserve every accepted directed input, including compatible legacy typed/reviewed-audio input, while invalidating only obsolete output. Do not duplicate introduction events or contact counters when carrying input forward.

Use an additive ledger for reply attempts and the source-turn/revision snapshots they answer. A reply attempt freezes an ordered, allowlisted public projection of all still-unanswered directed contributions. Include group members in source order; exclude OOC/inaudible speech. Source identity is the accepted turn/revision/member, not a new text copy presented as another introduction. Legacy input remains an explicit one-member projection.

Coverage must follow actual delivery. A text-only completed reply is available as completed text; a voiced reply is covered only by its fully confirmed completed speech, not by generated/unplayed text. Retain partial heard chunks as context. Do not infer semantic point coverage from a fragment, or treat NPC intentions as resolved campaign outcomes. A correction invalidates coverage of the superseded input revision while preserving the original generated/heard audit.

On A interrupted by B/C, the next answer must receive every unanswered A/B/C contribution exactly once, in source order, with the appropriate speaker/name context. Include heard portions of the prior reply so the NPC can avoid needless repetition. Never let a C capture erase B, and never rely on a recent-history excerpt as the only evidence that B still needs an answer.

Bound pending input and output queues. If all unanswered sources will not fit the reply/context budget, hold the new acceptance with recoverable input instead of truncating an older question. Provide an explicit, reasoned GM dismissal/resolution for intentionally abandoned questions; keep its audit.

## Bounded close and pause controls

Add a configurable short close window, explicit send/close and pause controls. Explicit reviewed **Send contributions together** is already a deliberate close and should not acquire a surprising additional delay. Automatic qualified input needs the bounded close policy, with acceptance independent of reply-worker occupancy. Do not quietly enable automatic multi-speaker sending while segmentation/room gates remain unqualified.

Account for received/transcribing input and predecessor gaps. A timeout cannot discard a pending source or stand in for GM consent. Timers, selection changes, cancellation and restart must produce deterministic held/recoverable state. Use the existing durable outbox and source-chain ledger, rather than a second untracked browser queue.

## Source-frame boundaries

The ASR source clock is currently local to each recording. Automatic endpoint pre-roll can reuse frames across captures. Add a stable microphone-stream ID and original sample/frame interval to captures, including microphone restarts. Preserve original PCM and source-word IDs; do not deduplicate merely because text resembles an earlier sentence. A deliberate repetition is new input. Deduplicate only demonstrably reused source frames, retaining their audit and complete first/last words. Missing or ambiguous timing stays held for review.

## Required verification

- A asks pay, B asks destination, C asks departure during the reply: one subsequent answer covers all unanswered points and preserves each attribution.
- Interrupt during generation, TTS, between chunks, and after fully heard speech. Generated/unplayed text never becomes heard coverage.
- B/C accepted or uploaded rapidly, with reordered/lost ACKs, missing predecessor, queued ASR, full queues, selection change, reload and restart. Every accepted source remains recoverable exactly once.
- Corrections before generation replace pending context atomically; later corrections keep heard evidence and require the established GM resolution/retry policy.
- Public prompt/history/recap privacy in EN/pt-BR, correct per-member introduction order and allowed reply contacts; no duplicate identity events.
- Pre-roll overlap retains every original frame/word and suppresses only demonstrated reused audio; actual repeated phrases remain distinct.
- Package/backup/delete/migration support for all new ledgers, with source-revision and delivery receipts preserved.
- Real local model/speech and browser microphone checks, with actual-engine timing/resource evidence distinguished from synthetic fixtures and deferred real-table gates.

After this work, finish accepted-boundary correction, linked overlap repeat/replace, accepted-history source replay, cross-device pending-source adoption and milestone-12 release checks. Keep the overall goal active until all required deliverables and actual-table gates are proven.
