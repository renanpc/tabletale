# TableTale 0.7.0 — local multi-character release

Milestones 05 and 06 add approved campaign knowledge and a recoverable application release on top of the voice workspace. Characters remain silent until the GM supplies a scene or dialogue. Independent profiles, voices and histories share one set of local engines.

## Added

- GM notes, private/common facts, witnessed events, classified intentions/outcomes, source evidence, explicit approval and immutable correction history.
- Timeline revelation gates and exact permitted knowledge snapshots per accepted turn. Optional conversation excerpts remain suggestions.
- Managed health-gated startup and owned-process shutdown; no LM Studio/prototype lifecycle changes.
- Runtime/audio-device settings, engine/GPU/disk/queue/playback/timing/failure diagnostics and local output checks.
- Versioned campaign/character packages, validated import preview and collision-safe independent copies; conversation JSON export.
- Consistent online backups, restore to a new directory, automatic pre-migration backups and tested migration recovery.
- Manual previewed retention of derived speech, portable CLI, local release ZIP and dependency/model/source manifest.

## Validation and measured performance

The release verification (private local verification) records automated, browser, real model, portability, fresh setup and production preservation checks. The real release session produced 22 successful voiced replies across three distinct voices, repeated switching and a voiced reply after restoring. Private codes, explicit sharing, GM-only/suggested/future exclusions and a closed-to-open correction were exercised against the loaded local Qwen model.

On this RTX 5090 PC with the existing local model: application lifespan initialization was 0.328 s, initial cached engine preparation 25.78 s, subsequent activation preparation median 0.031 s, warm reply median 2.625 s, median first text 0.335 s, median first audio 2.531 s. The production managed launch reached database/frontend readiness in 6.05 s without loading speech. These are observations for short replies, not latency promises; OS caches were not flushed. First audio follows validated model completion and speech synthesis. Automatic endpointing defaults to 1.8 s and is additional to processing time.

The earlier prototype baseline (private local verification) measured speech cold loading 18.39 s, warm synthesis 3.33 s and warm recognition 0.20 s on its particular fixture. Those component-only prompts/audio lengths differ from this release's turns; they are context, not a controlled speedup claim. GPU snapshots include the existing LM Studio and prototype. One lazy shared platform TTS worker is used; there is no model instance per stored NPC.

Recognition is additional to the reply timings above. The CPU component check (private local verification) measured 12.16/11.89 s for the complete 5.82-second fixture, Whisper preparation 3.15 s, TTS preparation 17.43 s and voice release 0.264 s. GPU allocation rose from 25,614 to 28,877 MiB with TTS resident and returned afterwards. The optional CUDA check (private local verification) recognized the same complete text in 1.205/0.136 s, with both recognition and TTS resident; synthesis still produced a valid 6.2-second clip. Observed allocation reached 31,852 of 32,607 MiB. CPU remains the default to preserve VRAM headroom; CUDA is selectable in Runtime settings, with a restart. These snapshots are not a continuous peak-memory measurement or a guarantee that other model workloads will fit.

## Limits and operation

Use the [voice workspace guide](voice-workspace.md), [knowledge guide](campaign-knowledge.md) and [portability/recovery guide](portability-and-recovery.md). Port 3002 is the new app; port 3001 remains the prototype. Python 3.12 and the locked Node/backend dependencies are the tested platform. Speech uses the existing tested local Chatterbox 0.1.7 interpreter and cached Whisper/Chatterbox weights.

Physical room acoustics and speaker audibility were not independently measured; headless media tests used synthetic local speech through the real browser capture/playback and local inference paths. Model behavior is stochastic: application-level recipient filtering is enforced, but perfect canon adherence or prompt following is not guaranteed. Input is English in the tested configuration. Package/backup size is limited to 512 MiB expanded. Imports make independent campaigns rather than merging. Recaps and knowledge context are bounded; originals remain durable. Retention removes only explicitly previewed derived speech.

LM Studio restart behavior is tested through HTTP transport loss/recovery, preserving the user's loaded model. A clean backend/frontend setup was exercised; a brand-new optional GPU environment was not installed because the existing runtime supplies inference. No cloud inference is used. Keep models cached before going offline.

## Desktop wrapper decision

The stable browser app plus managed launcher already supplies local startup, microphone, playback and process ownership. A wrapper would add packaging/runtime maintenance and another microphone-permission surface. This release remains browser-first. Electron/Tauri integration, autonomous NPC scenes, simultaneous speakers, additional engines and remote access are future work, outside milestones 00–06.
