# Milestone 11 implementation plan

**Status:** Software sequence implemented through schema 22; actual-room/release gates remain open. Schema 20 adds linked word-level repetition, schema 21 adds cross-device recorder handoff and schema 22 adds whole failed-capture recovery without analysis. This document records the historical implementation sequence; future-tense descriptions below are design context, not a current backlog. See [frame/revisions](11-source-frame-and-revision-plan.md), [linked repetition](11-linked-overlap-plan.md), whole recovery evidence (private local verification) and the current readiness checkpoint (private local verification). Preserve every requirement in [milestone 11](11-multi-speaker-turns.md); do not close it from synthetic/browser tests alone.

## 1. Pin and exercise the local segmentation adapter

Continue the [artifact/model investigation](../features/speaker-aware-conversations/models-and-decisions.md#milestone-11-investigation--2026-12-01). Evaluate FP32 and INT8 in the existing isolated CPU speaker service, with bounded threads and owned worker lifecycle. Retain the bundled license and exact hashes in the setup manifest. Do not change the main app's CUDA environment or add another default GPU model.

Inspect actual diarization/segmentation outputs before choosing an overlap contract. If the high-level API does not expose dependable overlap evidence, read the powerset frame outputs through a pinned CPU adapter rather than silently treating simultaneous voices as one person. Preserve explicit ambiguous spans; source separation is not guaranteed.

Record cold/warm wall-clock timing, memory and queue occupancy under ASR/LLM/TTS contention. Compare against the current single-speaker baseline. Use controlled synthetic/known-NPC audio only for runtime/boundary smoke; never enroll it as a player or claim it measures actual-room speaker accuracy. Real-player/guest validation remains deferred until the GM supplies recordings.

## 2. Preserve words and source order

Extend the Whisper worker with a detailed transcription operation returning the original full text, word timestamps and segment timestamps in one inference. Keep the existing string API compatible. Validate finite, bounded, ordered times and sample counts.

Retain the complete source capture. Align words to diarization spans without clipping pre-roll/final words. Each source word must belong to exactly one ordered accepted utterance or an explicitly unresolved span; never duplicate or silently drop a word at a boundary. Embedding crop padding is separate from transcript ownership. Unknown/short/overlapping spans do not inherit an adjacent participant's identity.

Version segmentation drafts. Re-analysis or manual split/merge creates explicit revisions with stable source-word/segment identities. Preserve the original timestamped transcript and recording for audit/recovery. Allow manual assignment and repeat/replace of ambiguous overlap without submitting both the replaced span and its replacement.

## 3. Add atomic ordered input groups

Schemas 14–18 are deployed; their migration checksums must remain unchanged. Ordered group/member revisions, audited receipt minimization, immutable recording analyses, recording/group bindings and source-chain/recovery ledgers are implemented. Schema 17 adds reply timing and unanswered-source carry-forward; schema 18 adds original source-frame ownership/reuse review. Use migration 19 or later for remaining queued/accepted-boundary and overlap revisions. Preserve original sequences, word/sample identities, text and frozen private/public snapshots. Update package/deletion/remapping together.

One committed group generates one reply, with the last clearly directed participant as the deterministic default addressee and an allowlisted set of eligible contacts. Keep complete per-utterance text and role; do not flatten several people into one apparent speaker. Current single-input APIs become compatible one-member groups or remain on a clearly isolated legacy path.

Refactor acquaintance acceptance into a reusable per-utterance transaction operation. Process members in source order and freeze their contact views after applying only events available at that point. Include a within-group source-order cutoff so a later introduction cannot rename an earlier member when history/retry projections are rebuilt. Event keys include stable segment/source identities and revisions.

Join contiguous final assignments to the same accepted contact/role into complete directed utterances before extracting introductions. Do not lose “My name is Mira” when its initial word was a boundary-uncertain draft span; do not assemble an introduction across different speakers. Preserve the underlying member/word/source identities when doing this.

The group reply row is an output envelope, not a fictional sequence of per-member NPC answers. Keep private castings in storage/GM responses; model configuration/history/recaps receive only allowlisted public member data and exact accepted words. OOC and inaudible members never become NPC input or introductions.

## 4. Integrate live grouping and interruption

Follow the [next concrete grouping/carry-forward plan](11-group-close-and-carry-plan.md), preserving the full milestone acceptance criteria.

Use a bounded configurable group-close window plus manual close/pause controls. Capture acceptance remains independent of the reply worker's busy state. A rapid B/C sequence during a reply to A must preserve both accepted contributions and order.

Order across captures uses source capture sequence and sample offsets, not HTTP completion time. Reject/hold a gap or late source explicitly; do not silently append an old utterance after a newer reply. Timers must close or surface a bounded review state rather than wait indefinitely. Keep the real IndexedDB outbox and current complete-utterance backpressure behavior.

Schema 16 adds stable original-activation capture chains and explicit predecessor sequences frozen in browser uploads. Missing transitive predecessors hold later speech. A GM may explicitly acknowledge a missing gap, while later arrivals remain quarantined until recovered as current input; reasons/consent are immutable and CAS/idempotency guarded. Legacy multi-speaker captures require an explicit ordering confirmation. The pending-recording selector makes held/late sources reachable. Existing request hashes omit unused optional fields.

Schema 17 connects this ledger to the configurable close window and B/C carry-forward, with immutable source-revision snapshots and evidence-based delivery. Received unreviewed sources hold automatic closure; explicit Answer pending input closes only accepted words. Schema 18 implements original worklet stream/frame clocks, PCM-equality validation, accepted-only ownership and explicit reuse/interrupted-stream review. Fully covered timed words remain as inaudible contributions; straddling/uncertain words require manual correction. New streams/frames preserve deliberate repetitions. The automated/browser/local-engine report records this implementation and its actual-room limits. Next finish atomic queued correction and accepted-boundary revisions.

Shared-room playback keeps the conservative echo policy. Correlate source audio with confirmed playback/reference intervals, hold uncertain echo/player overlap and retain a manual interrupt path. Automatic room-speaker barge-in remains unqualified until the actual-room test passes.

## 5. Review and correction interface

Show ordered draft utterances with times, complete text, private detected speaker, role, uncertainty/overlap and the NPC-visible contact. Provide boundary split/merge, manual speaker assignment, overlap repeat/replace and **send complete group** controls. Preview source order and the reply's eligible recipients before acceptance.

Group acceptance is idempotent and CAS guarded. Schema-14 reviewed groups already append immutable correction revisions, preserve original generated/heard evidence and stop affected output for explicit retry. The legacy whole-turn correction route rejects groups. Before-generation correction currently also requires explicit retry; add the planned atomic queued-group replacement when integrating live close/interruption controls. Boundary split/merge and overlap repeat must retain stable source-word ownership, rather than inventing new unrelated text identities.

Schema 15 adds pre-acceptance word-boundary split/merge, per-span private analysis hints, manual assignments, required review and source-audio replay. Accepted corrections currently preserve their exact original source ownership; accepted-boundary changes still need an audited revision operation. Add source replay links to accepted-history members as well as the current recording review. Cross-device recovery/adoption of server-acknowledged pending recordings remains milestone-12 work; current recovery retains the original recorder session.

## 6. Required verification

- Deterministic two/three-speaker segmentation/word-ownership tests, unknowns, short replies, overlap and source-boundary corrections.
- Atomic group acceptance, ordered introductions, no future-name leakage within a group, idempotency, reordering/gaps, interruption and before/after-generation corrections.
- Exact privacy checks for model inputs, history, recaps and addressee metadata, including both languages and contact merge/split state.
- Real browser microphone/PCM drafts, boundary/identity edits, grouping controls, outbox/backpressure, lost acknowledgement/reload, phone layout and deletion/restore.
- Actual installed adapter/Whisper/local-model smoke with honest input provenance, plus added critical-path/resource measurements. Expose reviewed mode if the segmentation latency budget is missed.
- Populated schema-13 migration, older package conversion, grouped-source deletion choices, full backup/restore and missing-worker/model fallback.

Actual held-out players, guests, acting voices, room-speaker echo and sustained table sessions remain release gates. Continue independent implementation while those recordings are deferred; do not mark the overall goal complete from synthetic or API tests.
