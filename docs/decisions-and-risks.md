# Decisions and risks

## Planned speaker feature decisions — 2026-12-01

Use one shared room microphone as the primary workflow, as confirmed by the GM. Separate the physical speaker, current fictional portrayal and each NPC's personal acquaintance. Prefer CPU speaker inference, calibrated open-set matching and explicit uncertain/manual states. Learn clear introductions automatically as NPC-specific reported beliefs while retaining GM approval for campaign facts and outcomes. Roleplaying intent, disguises and changes of character require explicit controls. The exact model/thresholds and overlap behavior remain subject to benchmarks. See [decisions and primary sources](features/speaker-aware-conversations/models-and-decisions.md), [behavior](features/speaker-aware-conversations/identity-and-knowledge.md) and [release gates](features/speaker-aware-conversations/validation.md). This is planned work; it does not change current runtime policy.

## Agreed product constraints

- Entirely local core operation.
- Many saved characters; one active speaking character in the first release.
- Independent profiles, intentions, histories, voices, and conversations.
- One freeform profile field with optional section headings.
- Silent startup and selection; the GM provides the scene.
- Reuse the working local inference engines initially.
- Preserve the existing Gundren prototype as a reference and fallback.

## Proposed technical decisions

| Decision | Reason | Validation |
|---|---|---|
| Shared engines | Avoid per-character model VRAM cost | Multi-character memory measurements |
| SQLite plus asset files | Appropriate for a local single-GM application | Restart, backup, migration, restore tests |
| Server-authoritative activation IDs | Prevent cross-character text/audio leakage | Switch under generation/playback load |
| Immutable per-turn profile/voice revisions | Avoid edits changing jobs already running | Revision trace and concurrent-edit checks |
| Local conversation history | Remove dependency on unstable response-ID chaining | Multi-turn continuation tests |
| Supervised speech worker | Track GPU jobs beyond asynchronous cancellation | Interrupt and worker-recovery tests |
| Explicit memory approval | Prevent accidental changes to campaign canon | Knowledge visibility tests |

## Milestone 00 decisions

- React + TypeScript + Vite selected; the proof contains reusable roster, editor, audio, and readiness components.
- Frozen UUID contracts and explicit service/repository protocols are implemented; persistent character operations remain milestone 01.
- Complete foundation Python pins and an npm lockfile are provided. GPU packages remain in the reference environment until worker integration.
- SQLite migrations use DELETE journaling on bundled SQLite 3.49.1. Verify an upstream-fixed runtime before enabling WAL ([upstream notice](https://sqlite.org/news.html)).
- Service discovery is read-only. Speech/transcription are honestly unavailable until their implementation milestones.
- Production UI uses local assets; CDN-based API documentation pages are disabled.

## Choices to settle during later implementation

Milestone 01 decisions: explicit persistent draft saves, append-only publication/restoration, record-wide optimistic concurrency, normalized portrait blobs, versioned copied templates, and inherited response settings. These are implemented and covered by the library verification (private local verification).

- Campaign knowledge visibility, approval and durable memory (milestone 05).
- Audio framing and chunk buffering protocol.
- Supported microphone and output-device selection in the target browser.
- Whether an optional desktop wrapper is justified after the browser release.
- Extension of the implemented reference-conditioning cache to conversation audio.
- Default audio retention and campaign backup policy.

These are implementation choices within the agreed scope, not blockers requiring a new product plan.

Milestone 04 decisions: retain reviewed recordings/original transcripts and use recording IDs as canonical acceptance keys; retry a reply as a new immutable attempt of the same user turn. Interrupt within an activation while discarding its old turn's output. Use contiguous sentence-sized speech chunks and actual per-chunk playback receipts, with all continuations queued in the browser. Capture automatic input as 24 kHz mono PCM with pre-roll and adjustable endpointing; keep native MediaRecorder for manual/PTT. Gate readiness on real engine preparation, bound obsolete preparation requests and expose worker exits/timeouts/recovery. Recap older context using bounded source-linked excerpts, preserve originals and exclude unconfirmed voiced output. Keep bookkeeping in the one initial system message so Qwen does not reject or imitate extra assistant annotations. Resolve immutable voice hashes inside the current data root after restoring a backup. See workspace verification (private local verification).

Milestone 03 decisions: use one durable server-authoritative activation generation and per-client monotonic selection intent; failed switches invalidate the old activation. Freeze published profile/voice/model/preferences at acknowledgement, retain every turn's snapshot, and require explicit reapply. Use transactional snapshots plus ordered scoped event polling in place of a WebSocket for now, with UUID idempotency and durable history for reconnect/retry. Keep local transcription occupied after cancellation, cancel HTTP generation, and discard old speech while its actual worker continues. Give active speech priority over queued previews with bounded eviction. Default Whisper to CPU int8 to share the current VRAM budget safely. Keep manual recording as the milestone-03 real pipeline; automatic detection, interruption refinement and transcript review remain milestone 04. Track playback separately from generated text. See switching verification (private local verification).

Milestone 02 decisions: one platform-owned lazy speech process using the existing tested GPU interpreter by default, with optional dedicated setup; offline cached weights; full immutable configuration in each durable preview job; serialized compute and bounded queue; running cancellation discards output without pretending CUDA stopped. Conditioning is cached as detached CPU tensors (LRU, four entries by default, at most 64 MiB). Explicit model release terminates the owned Windows process tree, including the venv child interpreter. Reference originals are retained, normalized/trimmed copies are immutable, preset revisions are append-only, and shared edits require confirmation. Independent preset copies can share immutable audio. Only Turbo-supported sampling controls are exposed; speed/volume are browser playback settings. Fresh optional runtime installation is documented but not exercised; real acceptance uses the existing pinned runtime. See voice verification (private local verification).

## Main risks and responses

- **Cold voice loading appears as silence:** show preparation explicitly; enable listening only when ready; provide independent test/replay.
- **Speaker echo triggers interruption:** offer push-to-talk and configurable interruption; test with headphones and speakers.
- **Old character audio plays after switching:** reject obsolete activation/turn IDs at every boundary.
- **Cancelling a task leaves GPU work running:** track worker occupancy; discard obsolete results; supervise stuck workers.
- **A model stream ends without a reply:** require valid completion, report error, allow retry without duplicating user turns.
- **Shared mutable voice settings:** pass immutable voice configuration with each job.
- **History or private knowledge leaks:** compose context from character-specific conversation and explicit visibility rules.
- **Profile edits change past interpretation:** preserve revisions and per-turn configuration references.
- **Dependencies regress:** pin known-working versions, retain lock/manifests, and test upgrades separately.
- **Disk usage grows indefinitely:** retention settings, cache quotas, usage reporting, and safe cleanup.
- **Model hallucinates campaign facts:** curated templates, source notes, explicit knowledge boundaries, GM corrections; do not promise perfect canon enforcement.
- **Data loss during updates/import:** migrations, backups, validation, rollback/recovery exercises.

## Out of scope for the first release

Autonomous multi-speaker simulations, player accounts, cloud synchronization, public hosting, LAN exposure, payments, and mandatory external services.


## Milestones 05–06 release decisions

Knowledge is GM-controlled, classified, revisioned and filtered before it reaches the model. Timeline positions are explicit revelation bounds; excerpts do not become canon automatically. Each accepted turn freezes permitted references, while retries preserve the same evidence.

Imports create independent campaigns with fresh structured IDs and atomic apply receipts. Campaign packages include GM notes; character packages omit GM/other-NPC knowledge. Backups reserve database writes through asset capture and restore only into a new directory. The 512 MiB expanded package cap and manual derived-speech cleanup are explicit release limits.

Managed launcher ownership combines random instance identity, a private shutdown token and process creation identity. It never owns LM Studio. Browser-first packaging avoids another desktop permission/runtime layer. CPU recognition remains the default for VRAM headroom; measured CUDA recognition is faster but the overlap check reached 31,852/32,607 MiB on this PC. Settings expose the choice without silently changing loaded models.

## Speaker-aware recovery — schema 22

Whole failed recordings may lack usable word alignment. Their independent repetitions therefore use a distinct whole-source operation; no original word IDs are fabricated. Resolving a failed predecessor and accepting its later repetition cannot be the same step when other received captures lie between them. The GM's complete review is saved as a durable reservation, the original received dependency is resolved atomically, and the repetition remains unaccepted until explicit commitment at its actual position. No name or dialogue is learned at reservation time. One bounded extra unreviewed recovery slot avoids a full-intake deadlock; fully reviewed reservations live on disk and do not consume unreviewed intake, allowing several failed roots to recover serially. Worker, byte and accepted-input bounds remain.

Exact commands, original hashes, full replacement words, casting and source/frame decisions remain checked. Saved drafts can be explicitly superseded, including by another physical repetition for the same original; old audio/reviews remain audit evidence. Lost save/commit ACKs survive reload and recorder takeover without automatic dialogue. Verification/deployment (private local verification), requirement audit (private local verification). Actual speaker/echo/table qualification stays open; the GM deferred real-player recordings.
