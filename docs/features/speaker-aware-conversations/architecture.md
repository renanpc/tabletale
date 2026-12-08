# Speaker feature architecture and implementation contracts

**Status:** Proposed. See [behavior](identity-and-knowledge.md) and [milestones](README.md#delivery-order).

## Current integration points

The current application has one selected NPC activation, one local transcription worker, one serialized TTS worker and SQLite persistence. `recordings` contain a whole capture and reviewed text; `conversation_turns` contain a GM input and one NPC reply. Speaker attribution does not exist yet.

| Existing file/component | Required change |
|---|---|
| `frontend/src/audioCapture.ts` | Preserve capture sequence/time ranges; support continued capture and explicit attribution review/backpressure. |
| `frontend/src/components/ConversationWorkspace.tsx` | Add table mode, participant chips, role controls, unresolved attribution and grouped input; stop labeling every input as GM. |
| `backend/rpg_platform/conversation_models.py` | Validated speaker/portrayal references, attribution revision, role, segment acceptance and turn-group commands. |
| `backend/rpg_platform/coordinator.py` | Join transcription and attribution, freeze accepted speaker context and maintain ordered NPC work. |
| `backend/rpg_platform/workspace_store.py` | Durable segments, corrections, per-utterance identity snapshots and speaker-aware context/recaps. |
| `backend/rpg_platform/turn_engines.py` | Speaker-aware inputs and local extraction adapter; remove the assumption that all user text comes from the GM. |
| `backend/rpg_platform/knowledge.py` | Reuse campaign/scene boundaries and source discipline; keep personal identity claims distinct from approved campaign facts. |
| `backend/rpg_platform/database.py` | Append checksummed migrations with pre-update backup; do not edit prior migrations. |
| `backend/rpg_platform/portability.py` and `conversation_delete.py` | Include new dependency graphs, identity evidence and deliberate biometric retention/export rules. |
| Existing process supervision, diagnostics and launcher | Add one owned CPU worker, lifecycle checks and measured timings; preserve LM Studio ownership. |

Before adding speaker examples to history, address the investigated context weakness: interrupted/empty assistant messages and completed fragments can teach the model to produce more fragments. Preserve the heard evidence as data, represent incomplete output explicitly, validate meaningful completed replies and retain a regression replay of the latest Gundren failure. Do not solve this by treating unplayed NPC speech as heard.

## Runtime pipeline

```mermaid
flowchart TD
    A[Room PCM capture plus scope and sequence] --> B[Validate and retain capture]
    B --> C[Speech segments and quality checks]
    C --> D[CPU speaker embedding and attribution]
    C --> E[Local Whisper transcription]
    D --> F[Join results in capture order]
    E --> F
    F --> G{Resolved and accepted?}
    G -->|No| H[GM review or anonymous policy]
    H --> G
    G -->|Yes| I[Freeze portrayal and NPC-visible context]
    I --> J[Commit introduction evidence and accepted input]
    J --> K[Build ordered input group]
    K --> L[LM Studio NPC generation]
    L --> M[Validate reply and recipient]
    M --> N[Existing local TTS and playback receipts]
```

Transcription and embedding can run concurrently in their separate workers. They must be joined before an utterance is auto-submitted. Unknown or unfinished attribution never inherits the last recognized player's name.

## Worker and model boundary

Add `SpeakerService` with an adapter protocol and a standalone `speaker_runtime.py`. Use a separate, pinned `.speaker-venv` or equivalent dedicated runtime so speaker packages cannot break the existing speech environment. Start with CPU execution and one shared embedding model. NPC count must not change model count.

Proposed operations: `prepare`, `embed`, `identify` and, when implemented, `segment`. Model identity includes package version, artifact hash, input sample rate, normalization and embedding dimension. Profile revisions record that identity; embeddings from incompatible model versions cannot be compared.

The worker accepts validated asset references under its owned data root, bounded arrays/settings and supported operations. It does not execute client-supplied code or arbitrary paths. Recordings/enrollment files pass duration, finite-sample and size validation. Normalize a derived analysis copy to the model's required sample rate; preserve original audio and the existing 24 kHz capture.

Keep actual operation occupancy until the process operation finishes. A cancelled recognition result is obsolete, not proof that CPU/model work stopped. Apply the existing owned-process-tree shutdown and restart supervision; no global Python termination. A missing model yields a clear setup/manual-mode path and must not trigger an implicit cloud request.

## Attribution algorithm

1. Select enrolled candidates from the current campaign and active table session. Keep GM detection available even when GM narration is not forwarded as player dialogue.
2. Measure voiced duration, clipping, level, noise and evidence of competing speakers. A proposed initial minimum is 1.5 seconds of usable speech for standalone automatic identification; calibrate it against short RPG lines rather than hard-coding it as guaranteed sufficient.
3. Extract embeddings from clean windows and compare them with several enrollment samples/prototypes per speaker.
4. Require the best score to exceed an empirically calibrated acceptance threshold, exceed the runner-up by a calibrated margin and remain consistent across usable windows. Store raw scores privately; do not present cosine similarity as a calibrated probability.
5. If no enrolled match is accepted, compare with anonymous session clusters under separate conservative rules. Reuse an anonymous cluster only when evidence supports it. Otherwise hold a provisional unknown rather than merging or proliferating contacts blindly.
6. Resolve the physical speaker's active portrayal and input role. Multiple possible characters produce a review state even if the physical match is excellent.
7. Map to the current NPC's permitted contact view. Check campaign, scene, hearing/presence and disguise/recognition overrides.
8. Freeze the attribution decision and public projection at acceptance. A later model result must not change a turn that is already generating or spoken.

“Yes”, laughter, whispering, changed acting voices and distant speech often lack sufficient evidence. They may use a recent confirmed interaction only as a **suggestion**, with a short explicit expiry; short-utterance carryover must not silently name a different speaker who interjects. Manual selection is always available.

Do not automatically adapt voiceprints from the system's own predictions. Only independently confirmed clean samples can update a profile. Maintain multiple reference samples instead of replacing the voiceprint with every utterance.

## Capture, grouping and interruption

The current UI pauses automatic capture while processing/reviewing a recording. Table mode needs a bounded capture queue so a second player's sentence is not lost while the first is transcribed. Refactor capture ownership separately from the reply worker's busy state.

- Every capture receives a client command ID, table-session ID, activation ID, capture sequence and monotonic sample/time offsets. Use server receipt time separately from acoustic timing.
- Preserve pre-roll, sentence pauses and capture-boundary continuity. Subsequent segmentation must not trim away a player's final words.
- Accept each utterance once using stable source-capture and segment IDs. Recognition retry, reconnect or re-segmentation cannot duplicate submissions or introduction events.
- One active NPC reply is generated at a time. A short, configurable group-close window may collect adjacent accepted contributions before a reply; its latency must be measured and it must not wait indefinitely for another player.
- The complete feature can place multiple ordered speaker utterances in one `input_group`. Generation sees each speaker's complete words and the NPC-visible context for that point in the group.
- If a new accepted group interrupts playback, retain actual played chunks and all new player contributions. Mark old generation obsolete using existing activation/attempt rules.
- An attribution correction before generation updates a pending group atomically. After generation starts, invalidate and offer an explicit retry. After playback, preserve evidence and let the GM decide whether to retcon.
- A queue-full event must be visible. Retain acknowledged captures for retry, cap memory/disk use, and never silently discard accepted speech. Stop/limit capture with a clear indicator before exceeding the cap.

Default shared-room playback should favor orderly turn taking. Keep browser echo cancellation enabled, but do not assume it eliminates loudspeaker feedback. Correlate candidate input with the actual playback timeline/reference, exclude confirmed NPC playback, and hold ambiguous echo/player overlap for review. Automatic barge-in in room-speaker mode should be enabled only after a successful calibration test; offer a reliable manual interrupt control.

## Persistence model

The following are proposed logical entities. Final migration numbers use the next available schema versions, beginning after the current schema 8; implementation must inspect the latest migration head.

| Entity | Important fields and invariants |
|---|---|
| `campaign_players` | Campaign, private display label, archive/version; never an NPC prompt source. |
| `player_characters` | Campaign, canonical private identity, optional GM sheet references; separate from current NPC `characters`. |
| `speaker_profiles` / revisions | Player, exact embedding-model identity, quality/calibration metadata, immutable reference revision. |
| `speaker_enrollment_assets` | Owned original/derived audio paths, hashes, sample quality and explicit retained/deleted state. |
| `speaker_embeddings` | Profile revision, model hash/dimension, bounded serialized vector and sample provenance; no raw pickle loading. |
| `table_sessions` | Campaign, input device/source, policy, language context and calibration revision. |
| `session_castings` | Player/profile to active PC and role, version and effective event/time range. |
| `speaker_clusters` | Session-scoped anonymous voice identity/provisional status; no automatic canonical name. |
| `utterance_segments` | Recording, capture sequence, start/end samples, transcript, original text, role, state and stable source ID. |
| `attribution_revisions` | Segment, match/anonymous/manual result, private candidate scores, speaker/profile/casting revisions and correction provenance. |
| `npc_contacts` | Campaign, NPC, private subject binding when known, opaque public contact reference and perception policy. |
| `npc_identity_events` | Heard name/alias/recognition/correction, NPC contact, scene position, evidence receipt and supersession links. |
| `input_groups` / membership | Ordered accepted segments, generation scope and frozen public speaker-context snapshots. |

Preserve the existing turn/attempt/audio model for NPC output. A turn gains an optional input-group reference and speaker-context version. Legacy turns remain GM/narrator input with no inferred player. Keep original `user_text` as a compatibility rendering, while the authoritative multi-speaker source is the group's ordered membership.

Personal identity events are append-only and projected into current acquaintance. An accepted input transaction validates the active scope, freezes attribution, records events and inserts/links the input group atomically. Generation only consumes committed groups. Voice/profile/casting edits affect later acceptance, not existing snapshots.

## API outline

All routes below are proposals. Use UUID validation, campaign ownership checks, request limits, expected-version writes, stable command IDs and the existing `LibraryError` patterns.

| Proposed route | Purpose |
|---|---|
| `GET/POST /api/campaigns/{id}/players` | Private player roster |
| `GET/POST /api/campaigns/{id}/player-characters` | PC records and casting choices |
| `POST /api/players/{id}/speaker-enrollments` | Upload/record bounded enrollment samples |
| `POST /api/speaker-enrollments/{id}/confirm` | Confirm sample-to-player association and publish a voice-profile revision |
| `DELETE /api/speaker-profiles/{id}` | Preview/confirm removal of biometric assets and embeddings |
| `POST /api/campaigns/{id}/table-sessions` | Start a room session with policy/calibration |
| `PUT /api/table-sessions/{id}/castings` | Explicit player-to-current-character/role assignment |
| Existing activation recording upload | Add table-session/capture metadata while retaining the legacy path |
| `GET /api/recordings/{id}/segments` | Ordered transcript/attribution review |
| `PUT /api/utterances/{id}/attribution` | Versioned correction, manual selection or unresolved state |
| `POST /api/activations/{id}/input-groups` | Atomically accept a list of resolved segments and freeze NPC-visible context |
| `GET /api/characters/{npc_id}/acquaintances` | Inspect only that NPC's projected contacts and evidence |
| `POST /api/acquaintances/{id}/corrections` | Superseding correction/retcon or explicit prior acquaintance |
| `GET /api/speaker/status` | Readiness, model, timings and queues without voiceprints |

Coordinator snapshots/events should expose source segment, public/private UI attribution views as appropriate, attribution revision, input-group state and reply addressee. Raw embeddings never belong in ordinary UI polling or exported diagnostics.

## NPC prompt and response contract

Build a single initial system message compatible with the installed Qwen template. Include the NPC profile, approved references and the **NPC-visible** participant projection. Pass chronological, attributed utterances as data within the supported message structure. Replace the unconditional “GM's input” assumption with role-aware rules: player dialogue is speech to the NPC; explicit GM narration establishes scene context; OOC material does not reach generation.

Names from private roster labels must not appear in serialized speaker data, history headers or recaps. Include introduced names only through the per-NPC projection or the actual current accepted utterance. Do not include an unplayed NPC sentence to manufacture continuity. Do not feed malformed one-word output as a normal complete assistant example.

Each reply has validated internal addressee metadata. Default to the last clearly directed speaker while instructing the model to answer every relevant contribution in the accepted group. If structured model output selects recipients, validate contact IDs against that group's allowed contacts; an invalid recipient cannot create a new contact or reveal its name. Spoken TTS receives only validated dialogue text, never identity JSON or private labels.

## Portability, deletion and recovery

- Maintain additive database migrations and a pre-update backup. Exercise migration from a populated schema-8 library.
- Extend package manifests, explicit table lists and ID remapping. Existing packages require a tested staged conversion/import path or an explicit matching-version workflow; do not bypass current schema checks.
- Campaign exports omit enrollment audio/embeddings by default. Allow an explicit option for trusted local backups that include biometric material. Restored exports without voiceprints keep fictional acquaintance but require re-enrollment for automatic physical matching.
- Deleting a voice profile removes its embeddings and enrollment files without silently deleting the NPC's fictional acquaintance. Deleting a PC/player requires a separate dependency preview.
- For conversation deletion, preview personal acquaintance dependencies. Offer an explicit choice to preserve a minimal evidence receipt or revoke those learned claims. The existing safeguard for approved campaign knowledge still applies. Never leave orphaned identity events or silently preserve an entire deleted recording as an enrollment sample.
- Model upgrades create new profile/index versions and require re-embedding/calibration where compatible. A missing/incompatible model makes attribution unavailable; it cannot reassign everyone to the best remaining candidate.
- A restart recovers pending captures/groups without double submission. A late result from an old activation cannot populate another NPC's contact state.
