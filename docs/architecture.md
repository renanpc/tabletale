# Architecture and data

## Planned extension: speaker-aware player conversations

The [speaker architecture proposal](features/speaker-aware-conversations/architecture.md) extends the implemented services with a local CPU speaker worker, private player/PC/casting records, attributed utterance groups and NPC-specific acquaintance projections. It preserves the existing activation, immutable attempt, worker ownership and approved campaign-knowledge boundaries. Only NPC-permitted identity context reaches LM Studio; enrollment and roster names stay private. Milestones 07–12 are planned and must not be interpreted as implemented components in the sections below.

## Proposed stack

Reuse the working engines:
- FastAPI local backend with authoritative state snapshots/ordered event polling.
- LM Studio local language-model service.
- Faster-Whisper transcription.
- Chatterbox Turbo speech synthesis.
- React + TypeScript + Vite frontend, selected and implemented in milestone 00.
- SQLite database and local asset files.

No new speech or language model is required for the initial application. Pin tested dependencies rather than adopting newer versions without verification.

## Service boundaries

Milestone 01 implements the campaign/character library in library.py with validated REST routes in library_api.py. Profile drafts and revisions are distinct; writes use record-wide compare-and-swap versions. Small normalized portrait PNGs are immutable SQLite blobs for atomic updates. See [library design](library.md).

Milestone 02 adds voice_assets/voice_store and their REST adapter, schema 4, immutable voice revisions and per-character preset assignments. Source and normalized audio files are content-addressed and retained. SpeechService owns a bounded durable queue and one lazy ProcessSpeechEngine subprocess. Jobs freeze all voice configuration; running cancellation keeps worker occupancy until completion and discards its output. The standalone Chatterbox runtime caches detached reference conditioning on CPU under entry/byte limits, verifies reference hashes, and writes validated non-silent WAVs. See [voice design and setup](voices.md).

Milestone 03 implements the single server-authoritative ConversationCoordinator, schema-5 named histories/activations/turns/events, immutable profile/voice/model configuration and idempotent command IDs. HTTP polling returns a consistent authoritative snapshot plus ordered scoped events and cursor; the initial release uses this instead of a WebSocket so reconnect does not depend on receiving every streaming delta. LocalLanguageModel streams only the selected conversation to the existing LM Studio endpoint. LocalTranscriber owns one lazy CPU-int8 Whisper process. Active speech has priority over queued previews; running obsolete local work keeps its slot. Browser submission and audio playback require the acknowledged IDs, and navigation stops recording/playback before old output can reach the new editor. See [coordinator contracts and recovery](conversations.md). Milestone 04 extends this real minimal typed/manual-recording workspace with automatic voice detection and fuller interruption/transcript tools.

Milestone 04 adds WorkspaceStore and schema 6: reviewed recordings with original transcripts, stable acceptance IDs, immutable prior reply attempts, individual chunk/text-span receipts and source-linked extractive context recaps. The coordinator can interrupt a current turn without changing NPC activation, invalidate its queued output and retain actual local-worker occupancy. Sentence/word spans up to 280 characters are synthesized and queued for continuous ordered playback. AutomaticMicrophone captures mono 24 kHz PCM through an AudioWorklet with 400 ms pre-roll, sustained onset and adjustable silence; native MediaRecorder handles manual/PTT input. Engine preparation gates readiness and retains only the occupied/latest pending selection. Current scoped snapshots drive UI loading, review, generation, synthesis, playback and recovery states. Profile drafts can be published/applied at an explicit new activation. The [workspace guide](voice-workspace.md) documents context, retry and recovery contracts.

| Component | Responsibility |
|---|---|
| Character repository | Profiles, revisions, voice assignments, templates, roster |
| Conversation repository | Sessions, turns, playback state, retries, archive |
| Campaign context service | Shared/private facts, GM timeline, per-NPC visibility |
| Conversation coordinator | Active character, turn state, switching, interruption |
| Model adapter | LM Studio discovery, streaming, completion validation |
| Transcription adapter | Audio validation and speech recognition |
| Speech worker | Own the loaded TTS model and serialize synthesis safely |
| Asset service | Reference audio, portraits, generated clips, retention |
| Diagnostics service | Health, timings, queue state, actionable failures |
| Frontend | Editors, roster, conversation, audio transport and playback |

Keep profile and voice choices immutable for each turn. Replace the prototype's global mutable voice-reference path.

## Shared engines and GPU work

Load one language model in LM Studio and share one transcription engine and one TTS worker across NPCs. Idle characters are stored data, not model instances.

Use bounded job queues and backpressure. Prioritize the active conversation. Preview jobs and background preparation must not starve it. Track readiness and GPU usage; measure actual memory consumption before choosing concurrency.

Cancelling an asynchronous task does not guarantee cancellation of an already-running GPU operation. Mark obsolete jobs, discard their results, and keep the worker busy until its underlying operation actually completes. For unresponsive workers, support supervised recovery.

Cache prepared voice conditioning only if the installed engine supports it safely. Key caches by voice asset hash, settings, and engine version; use bounded eviction.

Chatterbox accepts a reference path for generation: [official example](https://github.com/resemble-ai/chatterbox/blob/master/example_tts_turbo.py).

## Activation and switching

Maintain a server-authoritative activation generation.

1. Pause microphone submission and stop playback.
2. Invalidate the previous activation.
3. Save transcript and playback progress.
4. Cancel pending work or mark running jobs obsolete.
5. Select the new character, conversation, profile revision, and voice revision.
6. Prepare required assets and acknowledge activation.
7. Enable microphone submission only for the acknowledged activation.

Each command/event includes character_id, conversation_id, activation_id, turn_id, and event sequence. Audio additionally includes chunk_id and its text association. Accept playback only for the current activation.

Frontend and backend both reject stale results. Use a clearly framed audio protocol: either an audio envelope containing IDs, or ordered metadata plus binary with explicit association and validation. Do not infer character identity from whichever UI tab happens to be selected.

## Turn lifecycle

Model loading -> Ready -> Recording -> Transcribing -> Generating -> Synthesizing/Playing -> Ready.

Interruption transitions to recording the new utterance, while obsolete output is discarded. Errors are terminal for their affected operation and produce an actionable recovery state.

Use explicit acknowledgements for configuration and activation. Bound operation timeouts. Handle incomplete streams, disconnects, duplicate commands, reconnects, and unsupported model configuration.

Maintain conversation history locally instead of relying on LM Studio response IDs, which failed for follow-up requests in the prototype.

## Prompt and context construction

Compose the active profile revision, allowed campaign facts, approved NPC memories, conversation summary, and recent messages within a measured context budget.

Do not include GM-only information or another NPC's private facts. Treat retrieved notes as reference data, not instructions that override GM direction. Record which configuration and context revisions produced each turn.

Bound long conversations using summaries that preserve source references. Do not overwrite the original transcript. Keep inferred memories separate until approved.

## Data model

| Entity | Main fields/relationships |
|---|---|
| Campaign | ID, name, setting, defaults, timestamps, archive state |
| Character | Campaign ID, identity, tags, portrait asset, active profile and voice revisions |
| ProfileRevision | Character ID, text, version, timestamps, template provenance |
| VoicePreset / VoiceRevision | Reference asset IDs, supported settings, engine compatibility |
| Conversation | Character ID, name, scene, status, timestamps |
| Turn | Conversation ID, transcript, generated reply, revisions, completion/interruption/error state |
| AudioChunk | Turn ID, asset, text range, sequence, playback receipt |
| Memory / CampaignEvent | Content, provenance, approval state, visibility, timeline |
| Asset | Stable ID, type, relative path, hash, media metadata, retention |
| Job | Activation/turn IDs, type, queued/running/obsolete/completed/error state |

Use migrations, foreign keys, indexes for roster/history queries, and explicit transactions. Milestone 00 implements checksummed transactional migrations and uses DELETE journaling on Python 3.12's bundled SQLite 3.49.1. WAL remains deferred until a runtime with the upstream WAL-reset fix is verified. See [development decisions](development.md). Consistent online backup and staging restore are implemented in milestone 06; see [portability and recovery](portability-and-recovery.md).

## Files and portability

Proposed runtime layout:

```text
data/
  platform.sqlite3
  assets/
    portraits/
    voice-originals/
    voice-references/
    generated-audio/
    input-audio/
  backups/
  exports/
logs/
```

Use relative asset paths under a configurable data root. Never use character names as unique storage keys. Preserve originals when producing normalized audio.

Campaign exports contain a versioned manifest, records, and chosen assets. Exclude model weights, credentials, and machine-specific paths. Imports validate paths, resolve ID collisions, and show changes before applying them.

Backups must consistently capture database records and referenced assets, including active WAL state through the backup API rather than naive database-file copying.


## Knowledge and portability implementation

Milestone 05 adds KnowledgeStore and schema 7: immutable classified/approved knowledge revisions, explicit recipient sets and timeline revelation. Each accepted turn snapshots permitted references under the same database transaction as insertion. GM-only, suggested, rejected, archived and future entries never enter that snapshot. The model adapter combines it with the saved active profile and bounded same-character conversation in one initial system message.

Milestone 06 adds schema-8 import receipts, Portability, maintenance endpoints and the managed launcher. Campaign/character packages have versioned manifests, hashes, validated records and safe relative assets; structured IDs are remapped into an independent campaign. Backups reserve writes, snapshot SQLite through its backup API and capture assets before releasing the reservation. Restores validate/migrate staging then publish only a new directory. Imports/restore do not replace the live library. Derived speech retention is explicit and previewed. The launcher owns only its server/worker tree and validates instance/process creation identity; LM Studio stays external.
